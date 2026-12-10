"use client";

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import type { LabConfig } from "@labforge/schema";
import { cn } from "@/lib/utils/cn";
import {
  api,
  type ApiError,
  type BuildPhasesPayload,
  type BuildStatusPayload,
  type LabEndpoint,
} from "@/lib/api/client";
import { useLiveBus, type LiveBusEvent } from "@/lib/api/live-bus";
import { useImageActions } from "@/lib/api/images";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { StatusBadge } from "@/components/ui/status-badge";
import { Tile } from "@/components/ui/tile";
import { Segmented } from "@/components/ui/segmented";
import { effectiveNodeState, stateWord } from "@/lib/node-actions";
import { FailedBuildCard } from "@/components/monitor/FailedBuildCard";
import { LiveTopologyView } from "@/components/monitor/LiveTopologyView";
import {
  TimeScrubber,
  type ScrubberSample,
} from "@/components/monitor/TimeScrubber";

interface Lab {
  id: number;
  name: string;
  topology_slug: string;
  provider: string;
  status: string;
  workspace_path?: string | null;
  updated_at: string;
}

interface HeartbeatVm {
  hostname: string;
  state: string;
  ip?: string | null;
  os?: string | null;
  type?: string | null;
  roles?: string[];
}

/** A node the topology asked for that this lab never attempted — not down, not failed, never
 * started (a domain controller, or a firewall/router/camera whose role has no container path). */
interface NeverBuiltNode {
  hostname: string;
  reason: string;
}

interface HeartbeatPayload {
  lab_status?: string;
  vms?: HeartbeatVm[];
  log_tail?: string[];
  never_built?: NeverBuiltNode[];
  captured_at?: string | null;
}

interface FeedRow {
  id: string;
  t: string;
  src: string;
  level: "" | "op" | "warn" | "err";
  message: string;
}

type ViewTab = "live" | "topology" | "events" | "timeline" | "network" | "logs";

const TABS: { id: ViewTab; label: string }[] = [
  { id: "live", label: "Live" },
  { id: "topology", label: "Topology" },
  { id: "events", label: "Events" },
  { id: "timeline", label: "Timeline" },
  { id: "network", label: "Network" },
  { id: "logs", label: "Logs" },
];

function parseLogLevel(line: string): { level: FeedRow["level"]; src: string } {
  const lower = line.toLowerCase();
  if (/\b(error|fail|critical|alert)\b/.test(lower))
    return { level: "err", src: "log" };
  if (/\bwarn(ing)?\b/.test(lower)) return { level: "warn", src: "log" };
  if (/==> .*: Running provisioner/.test(line))
    return { level: "op", src: "prov" };
  if (line.startsWith("==>")) return { level: "op", src: "vagrant" };
  return { level: "", src: "log" };
}

function shortTime(iso?: string | null): string {
  if (!iso) {
    const d = new Date();
    return d.toTimeString().slice(0, 8);
  }
  try {
    return new Date(iso).toTimeString().slice(0, 8);
  } catch {
    return iso.slice(11, 19);
  }
}

function parseViewParam(raw: string | null): ViewTab {
  switch (raw) {
    case "live":
    case "topology":
    case "events":
    case "timeline":
    case "network":
    case "logs":
      return raw;
    default:
      return "live";
  }
}

export default function BuildMonitorPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const id = Number(params?.id);
  const enabled = Number.isFinite(id);

  const [lines, setLines] = React.useState<string[]>([]);
  const offsetRef = React.useRef(0);
  const [autoScroll, setAutoScroll] = React.useState(true);
  const scrollRef = React.useRef<HTMLPreElement | null>(null);
  // Build log can run thousands of lines across every node's provisioning
  // output in one blob (e.g. the Wazuh dashboard password only ever gets
  // printed once, buried in the middle of it) — a client-side filter is the
  // only way to find a specific line without scrolling the whole thing by
  // eye. Filtering is free: `lines` is already fully buffered in state.
  const [logFilter, setLogFilter] = React.useState("");

  // Tab state, persisted in ?view= so refresh keeps the selection.
  const initialView = React.useMemo(
    () => parseViewParam(searchParams?.get("view") ?? null),
    // run once on mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const [view, setView] = React.useState<ViewTab>(initialView);
  const setViewPersist = React.useCallback(
    (next: ViewTab) => {
      setView(next);
      try {
        const sp = new URLSearchParams(window.location.search);
        if (next === "live") sp.delete("view");
        else sp.set("view", next);
        const qs = sp.toString();
        router.replace(qs ? `?${qs}` : "?", { scroll: false });
      } catch {
        // best-effort URL sync; non-fatal.
      }
    },
    [router],
  );

  // SSH modal + Events filter local state.
  const [sshOpen, setSshOpen] = React.useState(false);
  const [sshFocusHost, setSshFocusHost] = React.useState<string | null>(null);
  const handleSshFocus = React.useCallback((hostname: string) => {
    setSshFocusHost(hostname);
    setSshOpen(true);
  }, []);
  const [eventsFilter, setEventsFilter] = React.useState<
    "" | "op" | "warn" | "err"
  >("");

  // Heartbeat-derived feed (live event log) — populated from WS.
  const [feed, setFeed] = React.useState<FeedRow[]>([]);
  const [latestHb, setLatestHb] = React.useState<HeartbeatPayload | null>(null);

  // Rolling heartbeat history for the Timeline scrubber. Capped to 120
  // samples (~10 min at default 5s heartbeat cadence) to bound memory.
  const HISTORY_CAP = 120;
  const [hbSamples, setHbSamples] = React.useState<
    ScrubberSample<HeartbeatPayload>[]
  >([]);
  const [scrubbedSample, setScrubbedSample] =
    React.useState<ScrubberSample<HeartbeatPayload> | null>(null);

  // Tail-of-build-log polling for the Logs tab embed (every 2s).
  const logsTabActive = view === "logs";
  const tailQ = useQuery<string[]>({
    queryKey: ["lab-log-tail", id],
    queryFn: () => api.getLabLog(id, 400),
    enabled: enabled && logsTabActive,
    refetchInterval: logsTabActive ? 2000 : false,
  });

  const labQ = useQuery<Lab>({
    queryKey: ["lab", id],
    queryFn: () => fetch(`/api/v1/labs/${id}`).then((r) => r.json()),
    enabled,
    // A deleted lab answers {detail}: stop asking instead of hammering 404s.
    refetchInterval: (q) => ((q.state.data as { detail?: unknown } | undefined)?.detail ? false : 6000),
  });

  // Topology is needed by the SSH / Network tabs and by the Live
  // topology view (which fetches it independently — both queries share
  // the cache via the same key).
  const topologyQ = useQuery<LabConfig>({
    queryKey: ["lab-topology", id],
    queryFn: () => api.getLabTopology(id),
    enabled,
    staleTime: Infinity,
  });

  const endpointsQ = useQuery<LabEndpoint[]>({
    queryKey: ["lab-endpoints", id],
    queryFn: () => api.labEndpoints(id),
    enabled: enabled && labQ.data?.provider === "docker",
    staleTime: 60_000,
    retry: 0,
  });

  const isTerminalRef = React.useRef(false);
  const statusQ = useQuery<BuildStatusPayload>({
    queryKey: ["build-status", id],
    queryFn: () => api.buildStatus(id),
    enabled,
    // Stop on errors (lab deleted) and slow right down once the build has finished.
    refetchInterval: (q) => {
      if (q.state.error) return false;
      const ph = q.state.data?.phase;
      return ph === "succeeded" || ph === "failed" || ph === "aborted" ? 15_000 : 3000;
    },
    retry: 0,
  });

  const phasesQ = useQuery<BuildPhasesPayload>({
    queryKey: ["build-phases", id],
    queryFn: () => api.buildPhases(id),
    enabled,
    refetchInterval: (q) => (q.state.error ? false : isTerminalRef.current ? 20_000 : 4000),
    retry: 0,
  });

  const phase = statusQ.data?.phase ?? "running";
  const isTerminal =
    phase === "succeeded" || phase === "failed" || phase === "aborted";
  isTerminalRef.current = isTerminal;

  // ----- live bus: build the rolling event feed
  const onLiveEvent = React.useCallback((ev: LiveBusEvent) => {
    if (ev.type !== "heartbeat" || !ev.data) return;
    const hb = ev.data as HeartbeatPayload;
    setLatestHb(hb);
    const capturedAt = hb.captured_at ?? new Date().toISOString();
    setHbSamples((prev) => {
      const last = prev[prev.length - 1];
      if (last && last.capturedAt === capturedAt) return prev;
      const next = [...prev, { capturedAt, data: hb }];
      return next.length > HISTORY_CAP ? next.slice(-HISTORY_CAP) : next;
    });
    if (!hb.log_tail || hb.log_tail.length === 0) return;
    const at = hb.captured_at ?? new Date().toISOString();
    const stamp = shortTime(at);
    setFeed((prev) => {
      const rows: FeedRow[] = hb.log_tail!.map((ln, i) => {
        const { level, src } = parseLogLevel(ln);
        return {
          id: `${at}-${i}-${ln.slice(0, 24)}`,
          t: stamp,
          src,
          level,
          message: ln,
        };
      });
      const merged = [...rows.reverse(), ...prev];
      // de-dupe by id, cap 30
      const seen = new Set<string>();
      const out: FeedRow[] = [];
      for (const r of merged) {
        if (seen.has(r.id)) continue;
        seen.add(r.id);
        out.push(r);
        if (out.length >= 30) break;
      }
      return out;
    });
  }, []);

  const { status: wsStatus } = useLiveBus(enabled ? id : null, {
    onEvent: onLiveEvent,
  });

  const qc = useQueryClient();
  const { golden: goldenMut } = useImageActions();
  const stopMut = useMutation<BuildStatusPayload, ApiError>({
    mutationFn: () => api.buildStop(id),
    onSuccess: (data) => {
      qc.setQueryData(["build-status", id], data);
      qc.invalidateQueries({ queryKey: ["lab", id] });
      qc.invalidateQueries({ queryKey: ["labs"] });
      toast.success("Build stopped", {
        description:
          data.phase === "aborted"
            ? "Vagrant subprocess signalled; workspace preserved."
            : `Phase: ${data.phase}`,
      });
    },
    onError: (err) => {
      toast.error("Could not stop build", { description: err.detail });
    },
  });

  const handleStop = (): void => {
    if (stopMut.isPending) return;
    const ok = window.confirm(
      "Stop this build?\n\nVagrant will be signalled (SIGTERM then SIGKILL). " +
        "The workspace and any VMs already created will be left in place — " +
        "you can re-run Build to retry or delete the lab to clean up.",
    );
    if (!ok) return;
    stopMut.mutate();
  };

  // ----- Stop / Start: Docker labs stop their containers and keep the data,
  // then start again from the same workspace. Other providers keep the old
  // behaviour (signal the build process).
  const haltMut = useMutation<unknown, ApiError>({
    mutationFn: () => api.haltLab(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["lab", id] });
      qc.invalidateQueries({ queryKey: ["labs"] });
      toast.success("Lab stopped", {
        description:
          labQ.data?.provider === "docker"
            ? "Containers are stopped. Data is kept; press Start to run it again."
            : "The VMs are powered off. Data is kept; press Start to boot them again.",
      });
    },
    onError: (err) => {
      toast.error("Could not stop the lab", { description: err.detail });
    },
  });
  const pauseMut = useMutation<unknown, ApiError>({
    mutationFn: () => api.pauseLab(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["lab", id] });
      qc.invalidateQueries({ queryKey: ["labs"] });
      toast.success("Lab paused", {
        description:
          "VM state is saved to disk. Press Resume for a fast restore.",
      });
    },
    onError: (err) => {
      toast.error("Could not pause the lab", { description: err.detail });
    },
  });
  const resumeMut = useMutation<unknown, ApiError>({
    mutationFn: () => api.resumeLab(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["lab", id] });
      qc.invalidateQueries({ queryKey: ["labs"] });
      qc.invalidateQueries({ queryKey: ["build-status", id] });
      toast.success("Starting the lab", {
        description:
          labQ.data?.provider === "docker"
            ? "Containers are coming back up."
            : "The VMs are booting/restoring.",
      });
    },
    onError: (err) => {
      toast.error("Could not start the lab", { description: err.detail });
    },
  });

  const handleHalt = (): void => {
    if (haltMut.isPending || stopMut.isPending) return;
    const isDocker = labQ.data?.provider === "docker";
    const ok = window.confirm(
      isDocker
        ? "Stop this lab?\n\nThe containers are stopped. Your data and the workspace are kept, " +
            "and you can start it again later."
        : "Stop this lab?\n\nThe VMs are powered off (vagrant halt). Your data and the workspace " +
            "are kept, and you can start it again later. For a faster round-trip that keeps RAM " +
            "state, use Pause instead.",
    );
    if (!ok) return;
    haltMut.mutate();
  };

  const handlePause = (): void => {
    if (pauseMut.isPending) return;
    const isDocker = labQ.data?.provider === "docker";
    const ok = window.confirm(
      isDocker
        ? "Pause this lab?\n\nThe containers are frozen in place (docker compose pause) — no CPU " +
            "use, but they stay fully resident in memory. Resume unfreezes them instantly, with no " +
            "restart."
        : "Pause this lab?\n\nThe VMs are suspended to disk (vagrant suspend), keeping their running " +
            "state in memory. Resume restores them quickly rather than rebooting.",
    );
    if (!ok) return;
    pauseMut.mutate();
  };

  // ----- Destroy action: DELETE /labs/{id} (the only backend route
  // that tears a lab down). On success we navigate to /labs.
  const destroyMut = useMutation<void, ApiError>({
    mutationFn: () => api.destroyLab(id),
    onSuccess: () => {
      // Stop every poll of this lab first, otherwise they answer 404 while the page navigates away.
      qc.removeQueries({
        predicate: (q) => Array.isArray(q.queryKey) && q.queryKey.includes(id),
      });
      toast.success("Lab destroyed");
      qc.invalidateQueries({ queryKey: ["labs"] });
      router.push("/labs");
    },
    onError: (err) => {
      toast.error("Could not destroy lab", { description: err.detail });
    },
  });

  const handleDestroy = (): void => {
    if (destroyMut.isPending) return;
    const ok = window.confirm(
      "Destroy this lab?\n\nAll VMs/containers, their data and the workspace " +
        "directory will be removed. This cannot be undone.",
    );
    if (!ok) return;
    destroyMut.mutate();
  };

  // ----- Reload: invalidate lab + topology + heartbeat queries.
  const handleReload = (): void => {
    qc.invalidateQueries({ queryKey: ["lab", id] });
    qc.invalidateQueries({ queryKey: ["lab-topology", id] });
    qc.invalidateQueries({ queryKey: ["build-status", id] });
    qc.invalidateQueries({ queryKey: ["build-phases", id] });
    qc.invalidateQueries({ queryKey: ["lab-log-tail", id] });
    toast.success("Reloaded");
  };

  const logQ = useQuery({
    queryKey: ["build-log", id, offsetRef.current],
    queryFn: async () => {
      const res = await api.buildLog(id, offsetRef.current);
      if (res.lines.length > 0) {
        setLines((prev) => {
          const merged = [...prev, ...res.lines];
          return merged.length > 5000 ? merged.slice(-5000) : merged;
        });
      }
      offsetRef.current = res.next_offset;
      return res;
    },
    enabled,
    refetchInterval: isTerminal ? false : 1500,
  });

  React.useEffect(() => {
    if (isTerminal) {
      logQ.refetch();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isTerminal]);

  React.useEffect(() => {
    if (!autoScroll) return;
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [lines, autoScroll]);

  if (!enabled) {
    return (
      <main className="page">
        <div className="banner err">Invalid lab id.</div>
      </main>
    );
  }

  const lab = labQ.data;
  // A Docker lab that is stopped, or whose build failed or only half came up, can be started again.
  // Windows machines whose disk can be saved as a local golden image.
  const windowsHosts = (topologyQ.data?.nodes ?? [])
    .filter((n) => String(n.config.os).startsWith("windows"))
    .map((n) => n.config.hostname);
  const handleGolden = (): void => {
    const hostName =
      windowsHosts.length === 1
        ? windowsHosts[0]
        : window.prompt(
            `Which machine? (${windowsHosts.join(", ")})`,
            windowsHosts[0],
          );
    if (!hostName || !windowsHosts.includes(hostName)) return;
    const name = window.prompt(
      "Name for the golden image? It is a copy of this machine's disk, kept only on this computer. The machine is stopped while it is copied.",
      `${hostName}-golden`,
    );
    if (!name) return;
    goldenMut.mutate(
      { source_id: `lab:${id}:${hostName}`, name },
      {
        onSuccess: () =>
          toast.success("Saving the golden image", {
            description: "Follow it on the Images page.",
          }),
        onError: (e) =>
          toast.error("Could not save the image", { description: e.message }),
      },
    );
  };

  const canResume =
    !!lab &&
    ["stopped", "paused", "failed", "partial"].includes(lab.status) &&
    phase !== "running";
  // Vagrant pause = vagrant suspend (RAM state saved to disk, VM powered
  // off). Docker pause = docker compose pause (cgroup-freeze, containers
  // stay resident in memory) — a different mechanism, but available for
  // every lab either way.
  const canPause = lab?.status === "running" && phase !== "running";
  const heartbeatVms: HeartbeatVm[] = latestHb?.vms ?? [];
  // The agent stops with the lab, so a stopped or paused lab may have no heartbeat at all:
  // list the machines the topology defines instead of an empty "No VMs reported yet".
  const fromTopology: HeartbeatVm[] =
    heartbeatVms.length === 0 && (lab?.status === "stopped" || lab?.status === "paused")
      ? (topologyQ.data?.nodes ?? []).map((n) => ({
          hostname: n.config.hostname,
          state: lab.status,
          ip: n.config.ip,
        }))
      : [];
  const vms = [...heartbeatVms, ...fromTopology].map((v) => ({
    ...v,
    state: effectiveNodeState(v.state, lab?.status),
  }));
  const runningVms = vms.filter((v) => v.state === "running").length;
  const totalVms = vms.length;
  // Nodes the topology asked for that this build never attempted (Docker: a domain controller,
  // or a firewall/router/camera whose role has no container path). These are not part of
  // runningVms/totalVms — that ratio is honestly 100% of what was actually built — but a lab
  // that's quietly missing nodes it was supposed to have must never just read as "N/N healthy"
  // with no sign anything is missing.
  const neverBuilt = latestHb?.never_built ?? [];
  const overall = phasesQ.data?.overall ?? "unknown";
  // A partial build (some machine unhealthy) also gets the card, until the lab recovers.
  // (Not when the build itself exited cleanly: then a partial lab is a machine that went
  // unhealthy afterwards, which the machine list shows, not a failed build.)
  const buildFailed =
    phase === "failed" || (lab?.status === "partial" && statusQ.data?.exit_code != null && statusQ.data.exit_code !== 0);
  const wsHealthy = wsStatus === "open";

  return (
    <main className="page">
      {/* ---- header: title, state chips, actions ---- */}
      <div className="mb-5 flex flex-wrap items-center gap-3 border-b border-border pb-4">
        <Link
          href="/monitor"
          className="text-xs text-muted-foreground hover:text-foreground"
        >
          Monitor
        </Link>
        <span className="text-muted-foreground" aria-hidden="true">
          /
        </span>
        <h1 className="text-base font-semibold">{lab?.name ?? `lab #${id}`}</h1>
        {lab?.status && <StatusBadge state={lab.status} size="sm" />}
        {lab?.provider && <Chip>{lab.provider}</Chip>}
        <Chip
          className={
            wsHealthy
              ? "border-[hsl(var(--ok)/0.5)] text-[hsl(var(--ok))]"
              : "border-[hsl(var(--warn)/0.5)] text-[hsl(var(--warn))]"
          }
        >
          {wsHealthy ? "Live" : `Live feed ${wsStatus}`}
        </Chip>

        <div className="ml-auto flex flex-wrap items-center gap-2">
          {(endpointsQ.data ?? []).map((ep) =>
            ep.url ? (
              <Button key={`${ep.host}-${ep.host_port}`} asChild size="sm">
                <a
                  href={ep.url}
                  target="_blank"
                  rel="noreferrer"
                  title={ep.url}
                >
                  Open {ep.label}
                </a>
              </Button>
            ) : (
              <Chip
                key={`${ep.host}-${ep.host_port}`}
                mono
                title={`${ep.label} on ${ep.host}`}
              >
                {ep.label} {ep.address}
              </Chip>
            ),
          )}
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setSshFocusHost(null);
              setSshOpen(true);
            }}
            aria-label={
              lab?.provider === "docker"
                ? "Show container shell commands"
                : "Show SSH commands"
            }
          >
            {lab?.provider === "docker" ? "Shell" : "SSH"}
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={handleReload}
            aria-label="Reload lab data"
          >
            Reload
          </Button>
          {windowsHosts.length > 0 &&
            lab?.provider === "docker" &&
            lab.status === "running" && (
              <Button
                variant="outline"
                size="sm"
                onClick={handleGolden}
                disabled={goldenMut.isPending}
              >
                Save Windows disk
              </Button>
            )}
          {canResume && (
            <Button
              size="sm"
              onClick={() => resumeMut.mutate()}
              disabled={resumeMut.isPending}
              aria-label="Start lab"
            >
              {resumeMut.isPending
                ? "Starting"
                : lab?.status === "stopped"
                  ? "Start"
                  : lab?.status === "paused"
                    ? "Resume"
                    : "Retry start"}
            </Button>
          )}
          {canPause && (
            <Button
              variant="outline"
              size="sm"
              onClick={handlePause}
              disabled={pauseMut.isPending}
              aria-label="Pause lab"
            >
              {pauseMut.isPending ? "Pausing" : "Pause"}
            </Button>
          )}
          {lab?.status !== "stopped" && lab?.status !== "paused" && (
            <Button
              variant="outline"
              size="sm"
              onClick={phase === "running" ? handleStop : handleHalt}
              disabled={stopMut.isPending || haltMut.isPending}
              aria-label={phase === "running" ? "Cancel build" : "Stop lab"}
            >
              {phase === "running"
                ? stopMut.isPending
                  ? "Cancelling"
                  : "Cancel build"
                : haltMut.isPending || stopMut.isPending
                  ? "Stopping"
                  : "Stop lab"}
            </Button>
          )}
          <Button
            variant="outline"
            size="sm"
            className="text-destructive hover:bg-destructive/10"
            onClick={handleDestroy}
            disabled={destroyMut.isPending}
            aria-label="Destroy lab"
          >
            {destroyMut.isPending ? "Destroying" : "Destroy"}
          </Button>
        </div>
      </div>

      {sshOpen && (
        <SshModal
          provider={lab?.provider ?? "virtualbox"}
          vms={vms}
          topologyHostnames={
            topologyQ.data?.nodes.map((n) => n.config.hostname) ?? []
          }
          focusHost={sshFocusHost}
          onClose={() => setSshOpen(false)}
        />
      )}

      {buildFailed && (
        <FailedBuildCard
          labId={id}
          labName={lab?.name ?? `lab #${id}`}
          provider={lab?.provider ?? "docker"}
          topology={topologyQ.data}
          phases={phasesQ.data}
          exitCode={statusQ.data?.exit_code}
          logLines={lines}
        />
      )}
      {!wsHealthy && wsStatus === "error" && (
        <div className="banner warn" style={{ marginBottom: 18 }}>
          <span>
            <b>No heartbeats.</b> WebSocket disconnected; polling fallback in
            effect.
          </span>
        </div>
      )}

      {/* ---- sub line and view switch ---- */}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <p className="text-xs text-muted-foreground">
          {latestHb?.captured_at
            ? `Last heartbeat ${shortTime(latestHb.captured_at)}. `
            : ""}
          {runningVms}/{totalVms || "?"} healthy
          {neverBuilt.length > 0 && (
            <span className="text-[hsl(var(--warn))]">
              {" "}
              ({neverBuilt.length} never built:{" "}
              {neverBuilt.map((n) => n.hostname).join(", ")})
            </span>
          )}
          {lab?.topology_slug ? `. Template ${lab.topology_slug}` : ""}
        </p>
        <Segmented
          className="ml-auto"
          aria-label="Monitor view"
          value={view}
          onChange={(v) => setViewPersist(v)}
          options={TABS.map((t) => ({ value: t.id, label: t.label }))}
        />
      </div>

      {/* ---- KPI strip (Live view only) ---- */}
      {view === "live" && (
        <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Tile
            label="Nodes up"
            value={
              <>
                {runningVms}
                <span className="text-base text-muted-foreground">
                  /{totalVms || 0}
                </span>
              </>
            }
            hint={
              neverBuilt.length > 0
                ? `${neverBuilt.length} never built`
                : latestHb?.captured_at
                  ? `Heartbeat ${shortTime(latestHb.captured_at)}`
                  : "No heartbeat yet"
            }
          />
          <Tile
            label="Errors"
            value={feed.filter((r) => r.level === "err").length}
            hint="In the event log"
            tone={feed.some((r) => r.level === "err") ? "bad" : "default"}
          />
          <Tile
            label="Warnings"
            value={feed.filter((r) => r.level === "warn").length}
            hint="In the event log"
            tone={feed.some((r) => r.level === "warn") ? "warn" : "default"}
          />
          <Tile
            label="Build phase"
            value={<span className="text-lg">{overall}</span>}
            hint={phase}
          />
        </div>
      )}

      {/* ---- main content row (per tab) ---- */}
      {view === "live" && (
        <>
          <div className="grid12">
            <div className="card s8">
              <div className="card-h">
                <h3>Live topology</h3>
                <div className="sub mono">
                  {latestHb?.captured_at
                    ? `last ${shortTime(latestHb.captured_at)}`
                    : "awaiting heartbeat"}
                </div>
                <div className="grow" />
                <span className={cn("badge", wsHealthy ? "live" : "warn")}>
                  <span className="d" />
                  {wsStatus}
                </span>
              </div>
              <div style={{ height: 540, position: "relative" }}>
                <LiveTopologyView labId={id} />
              </div>
            </div>

            <div className="card s4">
              <div className="card-h">
                <h3>Event log</h3>
                <div className="sub mono">
                  heartbeat tail · {feed.length} rows
                </div>
                <div className="grow" />
                <span className={cn("badge", wsHealthy ? "live" : "warn")}>
                  <span className="d" />
                  {wsHealthy ? "live" : "idle"}
                </span>
              </div>
              <div className="feed" style={{ maxHeight: 540 }}>
                {feed.length === 0 ? (
                  <div className="ev">
                    <span className="t">—</span>
                    <span className="src">waiting</span>
                    <span className="m" style={{ color: "var(--ink-mute)" }}>
                      No heartbeats received yet.
                    </span>
                  </div>
                ) : (
                  feed.map((row) => (
                    <div key={row.id} className="ev">
                      <span className="t">{row.t}</span>
                      <span className={cn("src", row.level && row.level)}>
                        {row.src}
                      </span>
                      <span className="m">{row.message}</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          <div className="card s12" style={{ marginTop: 18 }}>
            <div className="card-h">
              <h3>VMs · {totalVms}</h3>
              <div className="sub">click to SSH / RDP</div>
              <div className="grow" />
              <button className="btn sm" type="button" disabled>
                Compact
              </button>
            </div>
            {vms.length === 0 ? (
              <div
                className="card-b"
                style={{ color: "var(--ink-mute)", fontSize: 13 }}
              >
                No VMs reported yet. They will appear here once the agent sends
                a heartbeat.
              </div>
            ) : (
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "repeat(3, 1fr)",
                  gap: 1,
                  background: "var(--line)",
                }}
              >
                {vms.map((vm) => (
                  <VmCard
                    key={vm.hostname}
                    vm={vm}
                    labId={id}
                    onSsh={handleSshFocus}
                  />
                ))}
              </div>
            )}
            {neverBuilt.length > 0 && (
              <div
                className="card-b"
                style={{ borderTop: "1px solid var(--line)" }}
              >
                <div
                  className="sub"
                  style={{ marginBottom: 6, color: "var(--amber, #f59e0b)" }}
                >
                  Never built — these nodes do not exist in this lab at all
                </div>
                {neverBuilt.map((n) => (
                  <div
                    key={n.hostname}
                    className="mono"
                    style={{
                      fontSize: 12.5,
                      color: "var(--ink-mute)",
                      padding: "2px 0",
                    }}
                  >
                    <span style={{ color: "var(--ink)" }}>{n.hostname}</span> —{" "}
                    {n.reason}
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}

      {view === "topology" && (
        <div className="card s12">
          <div className="card-h">
            <h3>Topology</h3>
            <div className="sub mono">
              {latestHb?.captured_at
                ? `last ${shortTime(latestHb.captured_at)}`
                : "awaiting heartbeat"}
            </div>
            <div className="grow" />
            <span className={cn("badge", wsHealthy ? "live" : "warn")}>
              <span className="d" />
              {wsStatus}
            </span>
          </div>
          <div style={{ height: 720, position: "relative" }}>
            <LiveTopologyView labId={id} />
          </div>
        </div>
      )}

      {view === "events" && (
        <div className="card s12">
          <div className="card-h">
            <h3>Events</h3>
            <div className="sub mono">
              {feed.length} rows · heartbeat-derived
            </div>
            <div className="grow" />
            <div style={{ display: "flex", gap: 4 }}>
              {(["", "op", "warn", "err"] as const).map((lv) => (
                <button
                  key={lv || "all"}
                  type="button"
                  className={cn("btn sm", eventsFilter === lv && "act primary")}
                  onClick={() => setEventsFilter(lv)}
                >
                  {lv === "" ? "all" : lv}
                </button>
              ))}
            </div>
          </div>
          <div className="feed" style={{ maxHeight: 720 }}>
            {feed.filter((r) => !eventsFilter || r.level === eventsFilter)
              .length === 0 ? (
              <div className="ev">
                <span className="t">—</span>
                <span className="src">empty</span>
                <span className="m" style={{ color: "var(--ink-mute)" }}>
                  No events match the current filter.
                </span>
              </div>
            ) : (
              feed
                .filter((r) => !eventsFilter || r.level === eventsFilter)
                .map((row) => (
                  <div key={row.id} className="ev">
                    <span className="t">{row.t}</span>
                    <span className={cn("src", row.level && row.level)}>
                      {row.src}
                    </span>
                    <span className="m">{row.message}</span>
                  </div>
                ))
            )}
          </div>
        </div>
      )}

      {view === "timeline" && (
        <div className="card s12">
          <div className="card-h">
            <h3>Timeline</h3>
            <div className="sub mono">{hbSamples.length} samples</div>
            <div className="grow" />
          </div>
          <div style={{ padding: 16 }}>
            {hbSamples.length === 0 ? (
              <div style={{ color: "var(--ink-mute)", fontSize: 13 }}>
                No recorded samples yet. Heartbeats will start populating once
                the lab agent reports in.
              </div>
            ) : (
              <>
                <TimeScrubber
                  samples={hbSamples}
                  onSelect={setScrubbedSample}
                />
                <div style={{ marginTop: 18 }}>
                  <div
                    className="mono"
                    style={{
                      fontSize: 12,
                      color: "var(--ink-mute)",
                      marginBottom: 8,
                    }}
                  >
                    Snapshot{" "}
                    {scrubbedSample
                      ? new Date(scrubbedSample.capturedAt).toLocaleString()
                      : "—"}
                  </div>
                  {(() => {
                    const snap =
                      scrubbedSample?.data ??
                      hbSamples[hbSamples.length - 1]?.data;
                    const snapVms = snap?.vms ?? [];
                    if (snapVms.length === 0) {
                      return (
                        <div style={{ color: "var(--ink-mute)", fontSize: 13 }}>
                          No VMs in this sample.
                        </div>
                      );
                    }
                    return (
                      <div
                        style={{
                          display: "grid",
                          gridTemplateColumns: "repeat(3, 1fr)",
                          gap: 1,
                          background: "var(--line)",
                        }}
                      >
                        {snapVms.map((vm) => (
                          <VmCard
                            key={vm.hostname}
                            vm={vm}
                            labId={id}
                            onSsh={handleSshFocus}
                          />
                        ))}
                      </div>
                    );
                  })()}
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {view === "network" && (
        <NetworkView topology={topologyQ.data} vms={vms} />
      )}

      {view === "logs" && (
        <div className="grid12">
          <div className="card s8">
            <div className="card-h">
              <h3>Build log</h3>
              <div className="sub mono">
                {logFilter
                  ? `${lines.filter((ln) => ln.toLowerCase().includes(logFilter.toLowerCase())).length} / ${lines.length} lines`
                  : `${lines.length} lines`}
              </div>
              <div className="grow" />
              <button
                className="btn sm"
                type="button"
                onClick={() => setAutoScroll((v) => !v)}
              >
                {autoScroll ? "Auto-scroll on" : "Auto-scroll off"}
              </button>
            </div>
            <div style={{ padding: "0 14px 10px" }}>
              <input
                type="text"
                value={logFilter}
                onChange={(e) => setLogFilter(e.target.value)}
                placeholder='Search this log (e.g. "dashboard login", "error", a hostname)'
                className="mono"
                style={{
                  width: "100%",
                  boxSizing: "border-box",
                  padding: "6px 10px",
                  fontSize: 12,
                  borderRadius: 6,
                  border: "1px solid var(--line)",
                  background: "var(--bg)",
                  color: "var(--ink)",
                }}
              />
            </div>
            <pre
              ref={scrollRef}
              className="mono"
              style={{
                margin: 0,
                padding: 14,
                fontSize: 11.5,
                lineHeight: 1.5,
                maxHeight: 540,
                minHeight: 380,
                overflowY: "auto",
                background: "var(--bg-1)",
                color: "var(--ink-dim)",
              }}
            >
              {lines.length === 0 ? (
                <span style={{ color: "var(--ink-faint)" }}>
                  {logQ.isLoading
                    ? "Connecting…"
                    : lab?.provider === "docker"
                      ? "Waiting for docker compose up to start…"
                      : "Waiting for vagrant up to start…"}
                </span>
              ) : (
                (() => {
                  const needle = logFilter.trim().toLowerCase();
                  const visible = needle
                    ? lines
                        .map((ln, idx) => ({ ln, idx }))
                        .filter(({ ln }) => ln.toLowerCase().includes(needle))
                    : lines.map((ln, idx) => ({ ln, idx }));
                  if (visible.length === 0) {
                    return (
                      <span style={{ color: "var(--ink-faint)" }}>
                        No lines match &quot;{logFilter}&quot;.
                      </span>
                    );
                  }
                  return visible.map(({ ln, idx }) => {
                    const lower = ln.toLowerCase();
                    let color: string | undefined;
                    if (lower.includes("error")) color = "var(--red)";
                    else if (/\bwarn(?:ing)?\b/i.test(ln))
                      color = "var(--amber)";
                    else if (/==> .*: Running provisioner/.test(ln))
                      color = "var(--green)";
                    else if (ln.startsWith("==>")) color = "var(--blue)";
                    return (
                      <div key={idx} style={{ color }}>
                        {ln || " "}
                      </div>
                    );
                  });
                })()
              )}
            </pre>
          </div>
          <SidePanel
            lab={lab}
            status={statusQ.data}
            phase={phase}
            lines={lines.length}
          />
          <div className="card s12" style={{ marginTop: 18 }}>
            <div className="card-h">
              <h3>Lab log tail</h3>
              <div className="sub mono">
                polls every 2s · {tailQ.data?.length ?? 0} lines
              </div>
            </div>
            <pre
              className="mono"
              style={{
                margin: 0,
                padding: 14,
                fontSize: 11.5,
                lineHeight: 1.5,
                maxHeight: 320,
                overflowY: "auto",
                background: "var(--bg-1)",
                color: "var(--ink-dim)",
              }}
            >
              {tailQ.isLoading
                ? "Loading…"
                : !tailQ.data || tailQ.data.length === 0
                  ? "No log lines yet."
                  : tailQ.data.join("\n")}
            </pre>
          </div>
        </div>
      )}
    </main>
  );
}

// Service to tail by default per role tag — falls back to the first
// allowlisted service the API will actually accept (see NODE_LOG_SERVICES
// in build_runner.py) rather than guessing something it'll just 400 on.
function defaultLogService(roles: string[] | undefined): string {
  const r = roles ?? [];
  if (r.includes("freeradius") || r.includes("radius")) return "freeradius";
  if (
    r.includes("wazuh-manager") ||
    r.includes("wazuh-agent") ||
    r.includes("siem")
  )
    return "wazuh-agent";
  if (r.includes("captive-portal")) return "labforge-captive-portal";
  return "hostapd";
}

function VmCard({
  vm,
  labId,
  onSsh,
}: {
  vm: HeartbeatVm;
  labId: number;
  onSsh: (hostname: string) => void;
}) {
  const up = ["running", "starting", "unhealthy", "installing"].includes(vm.state);
  const suspended = vm.state === "suspended" || vm.state === "paused";
  const [logsOpen, setLogsOpen] = React.useState(false);
  const qc = useQueryClient();

  const nodeMut = useMutation<
    unknown,
    ApiError,
    "start" | "stop" | "pause" | "resume"
  >({
    mutationFn: (action) => {
      if (action === "start") return api.startNode(labId, vm.hostname);
      if (action === "stop") return api.stopNode(labId, vm.hostname);
      if (action === "pause") return api.pauseNode(labId, vm.hostname);
      return api.resumeNode(labId, vm.hostname);
    },
    onSuccess: (_data, action) => {
      qc.invalidateQueries({ queryKey: ["lab", labId] });
      const verb =
        action === "stop"
          ? "stopped"
          : action === "pause"
            ? "paused"
            : action === "resume"
              ? "resumed"
              : "started";
      toast.success(`${vm.hostname} ${verb}`);
    },
    onError: (err, action) => {
      toast.error(`Could not ${action} ${vm.hostname}`, {
        description: err.detail,
      });
    },
  });

  const confirmAndRun = (action: "stop" | "pause", message: string): void => {
    if (nodeMut.isPending) return;
    if (!window.confirm(message)) return;
    nodeMut.mutate(action);
  };

  return (
    <div style={{ background: "var(--bg)", padding: 16 }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          marginBottom: 6,
        }}
      >
        <span
          style={{
            width: 8,
            height: 8,
            borderRadius: "50%",
            background: up ? "var(--green)" : "var(--ink-faint)",
            boxShadow: up ? "0 0 8px rgba(10,124,74,0.6)" : undefined,
          }}
        />
        <div style={{ fontWeight: 600, fontSize: 14 }}>{vm.hostname}</div>
        <div style={{ flex: 1 }} />
        <span className={cn("badge", up ? "live" : "warn")}>
          <span className="d" />
          {stateWord(vm.state)}
        </span>
      </div>
      <div className="meta-line">
        {vm.ip ?? "no-ip"}
        {vm.os ? ` · ${vm.os}` : ""}
        {vm.type ? ` · ${vm.type}` : ""}
      </div>
      {vm.roles && vm.roles.length > 0 && (
        <div
          style={{ display: "flex", gap: 6, marginTop: 8, flexWrap: "wrap" }}
        >
          {vm.roles.slice(0, 4).map((r) => (
            <span key={r} className="tag">
              {r}
            </span>
          ))}
        </div>
      )}
      <div style={{ display: "flex", gap: 4, marginTop: 10 }}>
        <button
          className="btn sm"
          type="button"
          style={{ flex: 1, justifyContent: "center" }}
          onClick={() => onSsh(vm.hostname)}
        >
          SSH
        </button>
        {vm.ip ? (
          <a
            className="btn sm"
            href={`http://${vm.ip}/`}
            target="_blank"
            rel="noreferrer"
            style={{ flex: 1, justifyContent: "center" }}
            title="Opens the node's IP on port 80 in a new tab — not every role serves a web UI, so a connection error here just means this node doesn't"
          >
            Web
          </a>
        ) : (
          <button
            className="btn sm"
            type="button"
            disabled
            style={{ flex: 1, justifyContent: "center" }}
            title="No IP yet — waiting on a heartbeat"
          >
            Web
          </button>
        )}
        <button
          className="btn sm"
          type="button"
          disabled={!up}
          style={{ flex: 1, justifyContent: "center" }}
          onClick={() => setLogsOpen(true)}
          title={up ? undefined : "VM isn't running"}
        >
          Logs
        </button>
      </div>
      <div style={{ display: "flex", gap: 4, marginTop: 4 }}>
        {up && (
          <>
            <button
              className="btn sm"
              type="button"
              disabled={nodeMut.isPending}
              style={{ flex: 1, justifyContent: "center" }}
              onClick={() =>
                confirmAndRun(
                  "pause",
                  `Pause ${vm.hostname}?\n\nFreezes just this machine, keeping the rest of the lab running.`,
                )
              }
              title="Freeze just this machine, leaving the rest of the lab running"
            >
              Pause
            </button>
            <button
              className="btn sm"
              type="button"
              disabled={nodeMut.isPending}
              style={{ flex: 1, justifyContent: "center" }}
              onClick={() =>
                confirmAndRun(
                  "stop",
                  `Stop ${vm.hostname}?\n\nStops just this machine, leaving the rest of the lab running.`,
                )
              }
              title="Stop just this machine, leaving the rest of the lab running"
            >
              Stop
            </button>
          </>
        )}
        {!up && (
          <button
            className="btn sm"
            type="button"
            disabled={nodeMut.isPending}
            style={{ flex: 1, justifyContent: "center" }}
            onClick={() => nodeMut.mutate(suspended ? "resume" : "start")}
            title={
              suspended
                ? "Resume just this machine, leaving the rest of the lab alone"
                : "Start just this machine, leaving the rest of the lab alone"
            }
          >
            {nodeMut.isPending ? "Working…" : suspended ? "Resume" : "Start"}
          </button>
        )}
        {!up && suspended && (
          <button
            className="btn sm"
            type="button"
            disabled={nodeMut.isPending}
            style={{ flex: 1, justifyContent: "center" }}
            onClick={() =>
              confirmAndRun(
                "stop",
                `Stop ${vm.hostname}?\n\nStops just this machine, leaving the rest of the lab running.`,
              )
            }
            title="Stop just this machine, leaving the rest of the lab running"
          >
            Stop
          </button>
        )}
      </div>
      {logsOpen && (
        <NodeLogModal
          labId={labId}
          hostname={vm.hostname}
          defaultService={defaultLogService(vm.roles)}
          onClose={() => setLogsOpen(false)}
        />
      )}
    </div>
  );
}

const LOG_SERVICES = [
  "hostapd",
  "dnsmasq",
  "wazuh-agent",
  "freeradius",
  "labforge-captive-portal",
] as const;

function NodeLogModal({
  labId,
  hostname,
  defaultService,
  onClose,
}: {
  labId: number;
  hostname: string;
  defaultService: string;
  onClose: () => void;
}) {
  const [service, setService] = React.useState(defaultService);
  const logQ = useQuery<string[]>({
    queryKey: ["node-log", labId, hostname, service],
    queryFn: () => api.getNodeLog(labId, hostname, service, 200),
    refetchInterval: 4000,
  });

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`${hostname} logs`}
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(0,0,0,0.45)",
        zIndex: 1000,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: "var(--bg)",
          border: "1px solid var(--line)",
          borderRadius: 6,
          maxWidth: 760,
          width: "100%",
          maxHeight: "80vh",
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div
          className="card-h"
          style={{ borderBottom: "1px solid var(--line)" }}
        >
          <h3>{hostname} — logs</h3>
          <select
            className="btn sm"
            value={service}
            onChange={(e) => setService(e.target.value)}
            aria-label="Service to tail"
          >
            {LOG_SERVICES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          <div className="sub mono">
            {logQ.isFetching
              ? "refreshing…"
              : logQ.dataUpdatedAt
                ? "live · every 4s"
                : ""}
          </div>
          <div className="grow" />
          <button className="btn sm" type="button" onClick={onClose}>
            Close
          </button>
        </div>
        <pre
          className="mono"
          style={{
            margin: 0,
            padding: 14,
            fontSize: 12,
            overflow: "auto",
            whiteSpace: "pre-wrap",
            wordBreak: "break-all",
            color: "var(--ink-mute)",
            flex: 1,
          }}
        >
          {logQ.isLoading
            ? "Loading…"
            : (logQ.data ?? []).length === 0
              ? "No output — the guest may not be reachable, or this service hasn't logged anything yet."
              : logQ.data!.join("\n")}
        </pre>
      </div>
    </div>
  );
}

function SidePanel({
  lab,
  status,
  phase,
  lines,
}: {
  lab: Lab | undefined;
  status: BuildStatusPayload | undefined;
  phase: BuildStatusPayload["phase"];
  lines: number;
}) {
  return (
    <div className="card s4">
      <div className="card-h">
        <h3>Build</h3>
        <div className="sub mono">{phase}</div>
      </div>
      <div
        className="card-b"
        style={{ display: "flex", flexDirection: "column", gap: 12 }}
      >
        <SidePanelRow label="Lab status" value={lab?.status ?? "—"} />
        <SidePanelRow
          label="PID"
          value={status?.pid != null ? String(status.pid) : "—"}
          mono
        />
        <SidePanelRow
          label="Exit code"
          value={status?.exit_code != null ? String(status.exit_code) : "—"}
          mono
        />
        <SidePanelRow
          label="Workspace"
          value={lab?.workspace_path ?? "—"}
          mono
          small
        />
        <SidePanelRow label="Lines" value={String(lines)} mono />
        {phase === "failed" && (
          <div className="banner err">
            <span>Build failed. Inspect the log tail.</span>
          </div>
        )}
        {phase === "aborted" && (
          <div className="banner warn">
            <span>
              Build stopped. Re-run Build to retry, or delete the lab to clean
              up.
            </span>
          </div>
        )}
        {phase === "succeeded" && lab && (
          <div
            className="banner"
            style={{
              borderColor: "rgba(10,124,74,0.25)",
              background: "rgba(10,124,74,0.05)",
            }}
          >
            <span>
              Build succeeded.{" "}
              <Link
                href={`/labs/${lab.id}`}
                style={{ color: "var(--green)", fontWeight: 500 }}
              >
                Open live lab →
              </Link>
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

function SshModal({
  provider,
  vms,
  topologyHostnames,
  focusHost,
  onClose,
}: {
  provider: string;
  vms: HeartbeatVm[];
  topologyHostnames: string[];
  focusHost?: string | null;
  onClose: () => void;
}) {
  // Prefer running VMs; if none are up yet, fall back to topology
  // hostnames so the user at least sees what the lab WILL expose.
  const upHosts = vms
    .filter((v) => v.state === "running")
    .map((v) => v.hostname);
  const allHosts = upHosts.length > 0 ? upHosts : topologyHostnames;
  const [showAll, setShowAll] = React.useState(!focusHost);
  const hosts =
    !showAll && focusHost ? allHosts.filter((h) => h === focusHost) : allHosts;
  const stillBuilding = upHosts.length === 0;
  const isDocker = provider === "docker";

  const copy = React.useCallback((cmd: string) => {
    if (typeof navigator !== "undefined" && navigator.clipboard) {
      navigator.clipboard.writeText(cmd).then(
        () => toast.success("Copied", { description: cmd }),
        () => toast.error("Copy failed"),
      );
    }
  }, []);

  // Close on Escape.
  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="SSH commands"
      onClick={onClose}
      style={{
        position: "fixed",
        inset: 0,
        background: "rgba(0,0,0,0.45)",
        zIndex: 1000,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
      }}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          background: "var(--bg)",
          border: "1px solid var(--line)",
          borderRadius: 6,
          maxWidth: 560,
          width: "100%",
          maxHeight: "80vh",
          overflowY: "auto",
        }}
      >
        <div
          className="card-h"
          style={{ borderBottom: "1px solid var(--line)" }}
        >
          <h3>{isDocker ? "Container shell commands" : "SSH commands"}</h3>
          <div className="sub mono">
            {hosts.length} {isDocker ? "container(s)" : "VM(s)"}
          </div>
          <div className="grow" />
          <button className="btn sm" type="button" onClick={onClose}>
            Close
          </button>
        </div>
        <div
          style={{
            padding: 16,
            display: "flex",
            flexDirection: "column",
            gap: 10,
          }}
        >
          <div
            style={{
              color: "var(--ink-mute)",
              fontSize: 12,
              display: "flex",
              alignItems: "center",
              gap: 8,
            }}
          >
            <span>
              Run from this lab&apos;s workspace folder (shown on this page),
              the folder holding{" "}
              <code className="mono">
                {isDocker ? "docker-compose.yml" : "Vagrantfile"}
              </code>
              .
            </span>
            {!showAll && focusHost && (
              <button
                className="btn sm"
                type="button"
                style={{ flexShrink: 0 }}
                onClick={() => setShowAll(true)}
              >
                Show all hosts
              </button>
            )}
          </div>
          {stillBuilding && (
            <div className="banner warn">
              <span>Lab is still building.</span>
            </div>
          )}
          {hosts.length === 0 ? (
            <div style={{ color: "var(--ink-mute)", fontSize: 13 }}>
              No hostnames available yet.
            </div>
          ) : (
            hosts.map((h) => {
              const cmd = isDocker
                ? `docker compose exec ${h} bash || docker compose exec ${h} sh`
                : `vagrant ssh ${h}`;
              return (
                <div
                  key={h}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 8,
                    border: "1px solid var(--line)",
                    borderRadius: 4,
                    padding: "8px 10px",
                  }}
                >
                  <code
                    className="mono"
                    style={{
                      flex: 1,
                      fontSize: 12,
                      userSelect: "all",
                      wordBreak: "break-all",
                    }}
                  >
                    {cmd}
                  </code>
                  <button
                    className="btn sm"
                    type="button"
                    onClick={() => copy(cmd)}
                    aria-label={`Copy ssh command for ${h}`}
                  >
                    Copy
                  </button>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}

function NetworkView({
  topology,
  vms,
}: {
  topology: LabConfig | undefined;
  vms: HeartbeatVm[];
}) {
  const vmByHost = React.useMemo(() => {
    const m = new Map<string, HeartbeatVm>();
    for (const v of vms) m.set(v.hostname, v);
    return m;
  }, [vms]);

  // Aggregate the open-port set per node by walking topology edges.
  const portsByNodeId = React.useMemo(() => {
    const m = new Map<string, string[]>();
    if (!topology) return m;
    for (const e of topology.edges) {
      if (e.port == null) continue;
      const proto = e.protocol ?? "tcp";
      const label = `${e.port}/${proto}`;
      // Target node hosts the listening port; tag both ends so the
      // operator can see both sides of the conversation in the table.
      for (const id of [e.target, e.source]) {
        const cur = m.get(id) ?? [];
        if (!cur.includes(label)) cur.push(label);
        m.set(id, cur);
      }
    }
    return m;
  }, [topology]);

  if (!topology) {
    return (
      <div className="card s12">
        <div className="card-h">
          <h3>Network</h3>
        </div>
        <div
          className="card-b"
          style={{ color: "var(--ink-mute)", fontSize: 13 }}
        >
          Topology not yet available for this lab.
        </div>
      </div>
    );
  }

  return (
    <div className="card s12">
      <div className="card-h">
        <h3>Network</h3>
        <div className="sub mono">{topology.nodes.length} nodes</div>
      </div>
      <div style={{ overflowX: "auto" }}>
        <table
          className="mono"
          style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}
        >
          <thead>
            <tr
              style={{
                textAlign: "left",
                color: "var(--ink-mute)",
                borderBottom: "1px solid var(--line)",
              }}
            >
              <th style={{ padding: "8px 12px" }}>Hostname</th>
              <th style={{ padding: "8px 12px" }}>IP</th>
              <th style={{ padding: "8px 12px" }}>VLAN</th>
              <th style={{ padding: "8px 12px" }}>OS</th>
              <th style={{ padding: "8px 12px" }}>Ports</th>
              <th style={{ padding: "8px 12px" }}>State</th>
            </tr>
          </thead>
          <tbody>
            {topology.nodes.map((n) => {
              const hb = vmByHost.get(n.config.hostname);
              const ports = portsByNodeId.get(n.id) ?? [];
              const state = hb?.state ?? "—";
              return (
                <tr
                  key={n.id}
                  style={{ borderBottom: "1px solid var(--line)" }}
                >
                  <td style={{ padding: "8px 12px", color: "var(--ink)" }}>
                    {n.config.hostname}
                  </td>
                  <td style={{ padding: "8px 12px" }}>
                    {hb?.ip ?? n.config.ip}
                  </td>
                  <td style={{ padding: "8px 12px" }}>
                    {n.config.vlan ?? "—"}
                  </td>
                  <td style={{ padding: "8px 12px" }}>{n.config.os}</td>
                  <td style={{ padding: "8px 12px" }}>
                    {ports.length === 0 ? "—" : ports.join(", ")}
                  </td>
                  <td style={{ padding: "8px 12px" }}>
                    <span
                      className={cn(
                        "badge",
                        state === "running" ? "live" : "warn",
                      )}
                    >
                      <span className="d" />
                      {state}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SidePanelRow({
  label,
  value,
  mono,
  small,
}: {
  label: string;
  value: string;
  mono?: boolean;
  small?: boolean;
}) {
  return (
    <div>
      <div
        style={{
          fontSize: 11,
          color: "var(--ink-mute)",
          textTransform: "uppercase",
          letterSpacing: "0.06em",
        }}
      >
        {label}
      </div>
      <div
        className={mono ? "mono" : undefined}
        style={{
          marginTop: 4,
          fontSize: small ? 11 : 13,
          color: "var(--ink)",
          wordBreak: "break-all",
        }}
      >
        {value}
      </div>
    </div>
  );
}
