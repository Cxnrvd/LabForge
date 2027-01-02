"use client";

import * as React from "react";
import { BuildAdvice } from "@/components/monitor/FailedBuildCard";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal, Plus, X } from "lucide-react";

import { ConsolePane } from "@/components/monitor/live/console-pane";
import { ChaosPlanCard } from "@/components/monitor/live/chaos-plan";
import { FaultDialog } from "@/components/monitor/live/fault-dialog";
import { AtomicDrawer } from "@/components/monitor/live/atomic-drawer";
import { ProcessDialog } from "@/components/monitor/live/process-dialog";
import { RemoveDialog, RestoreDialog, SnapshotDialog } from "@/components/monitor/live/snapshot-dialogs";
import { DownloadDialog, UploadDialog } from "@/components/monitor/live/upload-dialog";
import { MachineActionMenu, type MachineAction } from "@/components/patterns/machine-menu";
import { MachineCard } from "@/components/patterns/monitor";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { ServiceLink, type ServiceHealth } from "@/components/ui/service-link";
import { Tile } from "@/components/ui/tile";
import { JobProgress } from "@/components/patterns/jobs";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type BuildPhasesPayload, type LabEndpoint } from "@/lib/api/client";
import { buildSteps, checkTally, eventClock, eventSpark, fileToBase64, machinesUp, parseTime } from "@/lib/live";
import { cn } from "@/lib/utils/cn";

export interface LiveVm {
  hostname: string;
  state: string;
  ip?: string | null;
  os?: string | null;
}

const NOT_BUILT = "Not built yet";
const UNAVAILABLE: Partial<Record<MachineAction, string>> = {
  "memory-dump": NOT_BUILT,
  "disk-image": NOT_BUILT,
};

function osKind(os: string | null | undefined): "linux" | "windows" | "other" {
  const v = (os ?? "").toLowerCase();
  return v.startsWith("windows") ? "windows" : v ? "linux" : "other";
}

function Card({ title, aside, children, className }: { title: string; aside?: React.ReactNode; children: React.ReactNode; className?: string }): React.ReactElement {
  return (
    <section className={cn("rounded-xl border border-line bg-elev", className)}>
      <header className="flex items-center gap-3 px-4 pt-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        {aside && <div className="ml-auto">{aside}</div>}
      </header>
      <div className="p-4 pt-3">{children}</div>
    </section>
  );
}

/** The Live tab: machine rail, four tiles, recent events and consoles. Building and failed builds replace the body. */
export function LiveTab({
  labId,
  labStatus,
  provider,
  createdAt,
  vms,
  endpoints,
  phases,
  buildPhase,
  failedBuild,
  onSsh,
  onCancelBuild,
  onOpenTimeline,
  onOpenLogs,
  onResume,
  logTail,
}: {
  labId: number;
  labStatus: string | undefined;
  provider: string | undefined;
  createdAt?: string;
  vms: LiveVm[];
  endpoints: LabEndpoint[];
  phases: BuildPhasesPayload | undefined;
  buildPhase: string;
  failedBuild: boolean;
  onSsh: (hostname: string) => void;
  onCancelBuild: () => void;
  onOpenTimeline: () => void;
  onOpenLogs: () => void;
  onResume: () => void;
  logTail: string[];
}): React.ReactElement {
  const qc = useQueryClient();
  const running = labStatus === "running" || labStatus === "partial";
  const building = buildPhase === "running" && !failedBuild && labStatus !== "stopped" && labStatus !== "paused";
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, []);

  const events = useQuery({ queryKey: ["lab-events", labId], queryFn: () => api.labEvents(labId), refetchInterval: 10_000, retry: 0 });
  const load = useQuery({ queryKey: ["lab-load", labId], queryFn: () => api.labLoad(labId), enabled: running, refetchInterval: 8_000, retry: 0 });
  const packs = useQuery({ queryKey: ["lab-packs", labId], queryFn: () => api.labPacks(labId), staleTime: 30_000, retry: 0 });
  const scenario = useQuery({ queryKey: ["scenario-state", labId], queryFn: () => api.scenarioState(labId), retry: 0 });

  const [consoles, setConsoles] = React.useState<string[]>([]);
  const [activeConsole, setActiveConsole] = React.useState<string | null>(null);
  const [split, setSplit] = React.useState(false);
  const openConsole = (host: string): void => {
    setConsoles((c) => (c.includes(host) ? c : [...c, host]));
    setActiveConsole(host);
  };
  const closeConsole = (host: string): void => {
    setConsoles((c) => c.filter((h) => h !== host));
    setActiveConsole((a) => (a === host ? (consoles.filter((h) => h !== host).at(-1) ?? null) : a));
  };

  const [uploadFor, setUploadFor] = React.useState<{ host: string; file: File | null } | null>(null);
  const [downloadFor, setDownloadFor] = React.useState<string | null>(null);
  const [dragHost, setDragHost] = React.useState<string | null>(null);

  const act = useMutation<unknown, ApiError, { host: string; what: "restart" | "reprovision" | "start" | "stop" }>({
    mutationFn: ({ host, what }) =>
      what === "restart" ? api.restartNode(labId, host) : what === "reprovision" ? api.reprovisionNode(labId, host) : what === "start" ? api.startNode(labId, host) : api.stopNode(labId, host),
    onSuccess: (_d, v) => {
      void qc.invalidateQueries({ queryKey: ["lab", labId] });
      void qc.invalidateQueries({ queryKey: ["lab-events", labId] });
      notify.success(`${v.host}: ${v.what === "reprovision" ? "setup is running again" : v.what === "restart" ? "restarted" : v.what === "start" ? "started" : "stopped"}`);
    },
    onError: (e, v) => notify.error(`Could not ${v.what} ${v.host}`, { description: e.detail }),
  });
  const upload = useMutation<unknown, ApiError, { host: string; file: File; directory: string }>({
    mutationFn: async ({ host, file, directory }) => api.uploadNodeFile(labId, host, { directory, name: file.name, content_base64: await fileToBase64(file) }),
    onSuccess: (r, v) => {
      notify.success(`Uploaded ${v.file.name}`, { description: `${(r as { path: string }).path} on ${v.host}` });
      setUploadFor(null);
    },
    onError: (e) => notify.error("Could not upload the file", { description: e.detail }),
  });

  const rebuild = useMutation<unknown, ApiError, string | undefined>({
    mutationFn: (host) => api.rebuildLab(labId, host),
    onSuccess: (_d, host) => {
      void qc.invalidateQueries({ queryKey: ["lab", labId] });
      void qc.invalidateQueries({ queryKey: ["labs"] });
      void qc.invalidateQueries({ queryKey: ["build-status", labId] });
      notify.success(host ? `Setting up ${host} again` : "Setting up every machine again");
    },
    onError: (e, host) => notify.error(host ? `Could not retry ${host}` : "Could not rebuild every machine", { description: e.detail }),
  });
  const [atomicFor, setAtomicFor] = React.useState<string | null>(null);
  const [processesFor, setProcessesFor] = React.useState<string | null>(null);
  const [faultFor, setFaultFor] = React.useState<string | null>(null);
  const faultList = useQuery({ queryKey: ["lab-faults", labId], queryFn: () => api.labFaults(labId), enabled: running, refetchInterval: 5_000, retry: 0 });
  const inject = useMutation<unknown, ApiError, { host: string; kind: string; value: string | null; seconds: number }>({
    mutationFn: ({ host, kind, value, seconds }) => api.injectFault(labId, host, { kind, value, seconds }),
    onSuccess: (_d, v) => {
      void qc.invalidateQueries({ queryKey: ["lab-faults", labId] });
      notify.success(`Fault running on ${v.host}`, { description: "It undoes itself when the time is up." });
      setFaultFor(null);
    },
    onError: (e, v) => notify.error(`Could not inject the fault on ${v.host}`, { description: e.detail }),
  });
  const undoFaults = useMutation<unknown, ApiError, string>({
    mutationFn: (host) => api.undoFaults(labId, host),
    onSuccess: (_d, host) => {
      void qc.invalidateQueries({ queryKey: ["lab-faults", labId] });
      notify.success(`Undid the faults on ${host}`);
    },
    onError: (e, host) => notify.error(`Could not undo the faults on ${host}`, { description: e.detail }),
  });
  const [snapshotFor, setSnapshotFor] = React.useState<string | null>(null);
  const [restoreFor, setRestoreFor] = React.useState<string | null>(null);
  const [removeFor, setRemoveFor] = React.useState<string | null>(null);
  const afterChange = (): void => {
    void qc.invalidateQueries({ queryKey: ["lab", labId] });
    void qc.invalidateQueries({ queryKey: ["lab-events", labId] });
    void qc.invalidateQueries({ queryKey: ["snapshots", labId] });
    void qc.invalidateQueries({ queryKey: ["lab-topology", labId] });
  };
  const snap = useMutation<unknown, ApiError, { host: string; what: "take" | "restore" | "delete"; name: string }>({
    mutationFn: ({ host, what, name }) =>
      what === "take" ? api.takeSnapshot(labId, host, name) : what === "restore" ? api.restoreSnapshot(labId, host, name) : api.deleteSnapshot(labId, host, name),
    onSuccess: (_d, v) => {
      afterChange();
      notify.success(v.what === "take" ? `Saved snapshot ${v.name} of ${v.host}` : v.what === "restore" ? `Restored ${v.host} to ${v.name}` : `Deleted snapshot ${v.name}`);
      if (v.what !== "delete") {
        setSnapshotFor(null);
        setRestoreFor(null);
      }
    },
    onError: (e, v) => notify.error(`Could not ${v.what === "take" ? "save the snapshot of" : v.what === "restore" ? "restore" : "delete the snapshot of"} ${v.host}`, { description: e.detail }),
  });
  const remove = useMutation<unknown, ApiError, string>({
    mutationFn: (host) => api.removeNode(labId, host),
    onSuccess: (_d, host) => {
      afterChange();
      closeConsole(host);
      setRemoveFor(null);
      notify.success(`Removed ${host} from the lab`);
    },
    onError: (e, host) => notify.error(`Could not remove ${host}`, { description: e.detail }),
  });

  const handleAction = (host: string, action: MachineAction): void => {
    switch (action) {
      case "atomic":
        return setAtomicFor(host);
      case "processes":
        return setProcessesFor(host);
      case "triage":
        window.open(api.nodeTriageUrl(labId, host), "_blank", "noopener");
        notify.success(`Collecting evidence from ${host}`, { description: "The download starts when the bundle is ready." });
        return;
      case "fault":
        return setFaultFor(host);
      case "snapshot":
        return setSnapshotFor(host);
      case "compare":
        window.location.href = `/monitor/${labId}/snapshots/${encodeURIComponent(host)}`;
        return;
      case "restore":
        return setRestoreFor(host);
      case "remove":
        return setRemoveFor(host);
      case "console":
        return openConsole(host);
      case "copy-ssh":
      case "credentials":
        return onSsh(host);
      case "upload":
        return setUploadFor({ host, file: null });
      case "download":
        return setDownloadFor(host);
      case "restart":
        return act.mutate({ host, what: "restart" });
      case "reprovision":
        return act.mutate({ host, what: "reprovision" });
      case "start":
        return act.mutate({ host, what: "start" });
      case "stop":
        return act.mutate({ host, what: "stop" });
      default:
        return;
    }
  };

  const restarts = events.data?.restarts ?? {};
  const verify = packs.data?.verify ?? null;
  const failingHosts = new Set(
    Object.entries(verify?.hosts ?? {})
      .filter(([, h]) => h.status !== "ok")
      .map(([h]) => h),
  );
  const healthFor = (host: string, up: boolean): ServiceHealth | undefined => {
    if (!up) return "down";
    if (!verify?.hosts[host]) return undefined;
    return failingHosts.has(host) ? "degraded" : "healthy";
  };

  const { up, total } = machinesUp(vms.map((v) => v.state));
  const tally = checkTally(verify);
  const ev = events.data?.events ?? [];
  const lastHour = eventSpark(ev, now);
  const noise = scenario.data?.run?.options?.noise ?? null;
  const noiseOn = scenario.data?.run?.status === "running" && !!noise;
  const created = parseTime(createdAt);
  const elapsed = Number.isNaN(created) ? 0 : Math.max(0, Math.round((now - created) / 1000));
  const stuck = Object.entries(phases?.per_vm ?? {}).find(([, p]) => p === "failed") ?? Object.entries(phases?.per_vm ?? {}).find(([, p]) => p !== "ready");

  const phaseWord = (host: string): string => {
    const p = phases?.per_vm[host];
    return p === "ready" ? "Up" : p === "failed" ? "Failed" : p ? (p === "provisioning" ? "Provisioning" : p === "downloading" || p === "importing" ? "Importing" : "Starting") : "Waiting";
  };
  const buildRail = (
    <>
      {vms.map((vm) => {
        const word = phaseWord(vm.hostname);
        return (
          <div key={vm.hostname} className="flex items-center gap-2 rounded-lg border border-line bg-bg px-3 py-2.5">
            <span aria-hidden="true" className={cn("size-2 shrink-0 rounded-full", word === "Up" ? "bg-ok" : word === "Failed" ? "bg-err" : "bg-ink-faint")} />
            <span className="font-mono text-[13px] font-semibold">{vm.hostname}</span>
            {vm.ip && <span className="font-mono text-xs text-ink-mute">{vm.ip}</span>}
            <span className="ml-auto text-xs text-ink-mute">{word}</span>
          </div>
        );
      })}
    </>
  );

  const rail = (
    <>
      {vms.length === 0 && <p className="px-1 text-xs text-ink-mute">No machines reported yet. They appear here once the lab sends its first update.</p>}
      {vms.map((vm) => {
        const upNow = vm.state === "running";
        const mine = endpoints.filter((e) => e.host === vm.hostname);
        const stat = load.data?.machines[vm.hostname];
        const machine = { hostname: vm.hostname, running: upNow, os: osKind(vm.os) };
        const n = restarts[vm.hostname] ?? 0;
        return (
          <div
            key={vm.hostname}
            onDragOver={(e) => {
              if (upNow && e.dataTransfer.types.includes("Files")) {
                e.preventDefault();
                setDragHost(vm.hostname);
              }
            }}
            onDragLeave={() => setDragHost((h) => (h === vm.hostname ? null : h))}
            onDrop={(e) => {
              e.preventDefault();
              setDragHost(null);
              const file = e.dataTransfer.files[0];
              if (file && upNow) setUploadFor({ host: vm.hostname, file });
            }}
            className={cn("relative rounded-lg", dragHost === vm.hostname && "outline-dashed outline-2 outline-info")}
          >
            <MachineCard
              hostname={vm.hostname}
              ip={vm.ip ?? undefined}
              running={upNow}
              cpu={stat?.cpu}
              ram={stat?.ram}
              onSelect={() => upNow && openConsole(vm.hostname)}
              menu={
                <MachineActionMenu machine={machine} onAction={(a) => handleAction(vm.hostname, a)} unavailable={UNAVAILABLE}>
                  <Button size="icon" variant="ghost" aria-label={`Actions for ${vm.hostname}`}>
                    <MoreHorizontal aria-hidden="true" />
                  </Button>
                </MachineActionMenu>
              }
              services={
                (mine.length > 0 || n > 0) && (
                  <>
                    {mine.map((s) => (
                      <ServiceLink key={`${s.label}-${s.host_port}`} name={s.label} address={s.address} href={s.url ?? undefined} health={healthFor(vm.hostname, upNow)} />
                    ))}
                    {(faultList.data?.active[vm.hostname] ?? []).map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        onClick={() => undoFaults.mutate(vm.hostname)}
                        title="Undo the faults on this machine now"
                        className="inline-flex h-5 items-center gap-1 rounded bg-err-t px-1.5 text-[11px] font-medium text-err-fg outline-none focus-visible:ring-2 focus-visible:ring-info"
                      >
                        {f.label} · Undo now
                      </button>
                    ))}
                    {n > 0 && (
                      <span className="inline-flex h-5 items-center rounded bg-warn-t px-1.5 text-[11px] font-medium text-warn-fg" title="It stopped and came back on its own">
                        Restarted {n}×
                      </span>
                    )}
                  </>
                )
              }
            />
            {dragHost === vm.hostname && (
              <div className="pointer-events-none absolute inset-0 grid place-items-center rounded-lg bg-info-t text-xs font-medium text-info-fg">Drop to upload to {vm.hostname}:/tmp</div>
            )}
          </div>
        );
      })}
    </>
  );

  const main = building ? (
    <Card title="Building this lab">
      <JobProgress
        steps={buildSteps(phases?.per_vm ?? {}, provider, false)}
        elapsed={`${Math.floor(elapsed / 60)} min ${String(elapsed % 60).padStart(2, "0")} s`}
        onCancel={onCancelBuild}
      />
    </Card>
  ) : failedBuild ? (
    <Card title="Build failed" aside={<span className="text-xs text-ink-mute">The lab stopped before it finished</span>}>
      <div className="space-y-3">
        <JobProgress steps={buildSteps(phases?.per_vm ?? {}, provider, true)} elapsed="n/a" failure={null} className="[&>div:last-child]:hidden" />
        <BuildAdvice logLines={logTail} />
        <pre aria-label="End of the build log" className="max-h-44 overflow-auto rounded-md bg-[#0a0a0a] p-3 font-mono text-xs leading-relaxed text-[#e6e6e6]">
          {logTail.slice(-3).join("\n") || "No log output yet."}
        </pre>
        <div className="flex flex-wrap gap-2">
          {stuck && (
            <Button loading={rebuild.isPending && rebuild.variables === stuck[0]} disabled={rebuild.isPending} onClick={() => rebuild.mutate(stuck[0])}>
              Retry {stuck[0]} only
            </Button>
          )}
          <Button variant="secondary" onClick={onResume}>
            Retry from this step
          </Button>
          <Button variant="secondary" loading={rebuild.isPending && !rebuild.variables} loadingLabel="Rebuilding" disabled={rebuild.isPending} onClick={() => rebuild.mutate(undefined)}>
            Rebuild everything
          </Button>
          <Button variant="ghost" onClick={onOpenLogs}>
            Open full log
          </Button>
        </div>
      </div>
    </Card>
  ) : (
    <div className="space-y-4">
      {!running && <Callout tone="info">The lab is {labStatus ?? "not running"}. Start it to open consoles and run actions.</Callout>}
      <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(170px,1fr))]">
        <Tile label="Machines up" value={`${up} / ${total}`} hint={total === 0 ? "None reported" : up === total ? "All answering" : `${total - up} not answering`} tone={total > 0 && up < total ? "warn" : "default"} />
        <Tile
          label="Checks passing"
          value={tally ? `${tally.passing} / ${tally.total}` : "n/a"}
          hint={tally ? (tally.passing === tally.total ? "All passing" : `${tally.total - tally.passing} failing`) : "Not run yet"}
          tone={tally && tally.passing < tally.total ? "bad" : "default"}
        />
        <Tile label="Events" value={ev.filter((e) => now - parseTime(e.at) < 3600_000).length} hint="last hour" spark={lastHour.some((n) => n > 0) ? lastHour : undefined} />
        <Tile label="Noise" value={noiseOn ? (noise === "low" ? "Low" : noise === "high" ? "High" : "Medium") : "Off"} hint={noiseOn ? "Background traffic on" : "No scenario adding it"} />
      </div>

      <Card title="Recent events" aside={<Button variant="ghost" size="sm" onClick={onOpenTimeline}>Open timeline</Button>}>
        {events.isPending ? (
          <p className="text-xs text-ink-mute">Loading events…</p>
        ) : ev.length === 0 ? (
          <p className="text-[13px] text-ink-mute">Nothing has changed yet. Machines going down or coming back appear here.</p>
        ) : (
          <ol className="m-0 list-none space-y-2 p-0">
            {ev.slice(0, 6).map((e, i) => (
              <li key={`${e.at}-${i}`} className="grid grid-cols-[44px_10px_1fr] items-start gap-2">
                <span className="font-mono text-xs text-ink-mute">{eventClock(e.at)}</span>
                <span aria-hidden="true" className={cn("mt-1.5 size-2 rounded-full", e.kind === "down" || e.kind === "detection" ? "bg-err" : e.kind === "healed" ? "bg-warn" : "bg-ok")} />
                <div className="rounded-md border border-line bg-bg-1 px-3 py-2">
                  <div className="text-[13px] font-medium">{e.title}</div>
                  {e.detail && <div className="text-xs text-ink-mute">{e.detail}</div>}
                </div>
              </li>
            ))}
          </ol>
        )}
      </Card>

      <ChaosPlanCard labId={labId} hosts={vms.filter((v) => v.state === "running").map((v) => v.hostname)} running={running} />

      <Card
        title="Consoles"
        aside={
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button size="sm" variant="ghost" aria-label="Open a console" disabled={!running}>
                <Plus aria-hidden="true" /> New
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {vms.filter((v) => v.state === "running").map((v) => (
                <DropdownMenuItem key={v.hostname} onSelect={() => openConsole(v.hostname)}>
                  {v.hostname}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        }
      >
        {consoles.length === 0 ? (
          <p className="text-[13px] text-ink-mute">No console open. Pick a machine&apos;s name, or Open console in its menu.</p>
        ) : (
          <>
            <div role="tablist" aria-label="Consoles" className="mb-2 flex flex-wrap gap-1.5">
              {consoles.map((h) => (
                <span key={h} className={cn("inline-flex h-7 items-center gap-1 rounded-md border px-2 font-mono text-xs", activeConsole === h ? "border-line-2 bg-bg-2" : "border-line")}>
                  <button type="button" role="tab" aria-selected={activeConsole === h} className="cursor-pointer" onClick={() => setActiveConsole(h)}>
                    {h}
                  </button>
                  <button type="button" aria-label={`Close the console on ${h}`} className="cursor-pointer text-ink-mute hover:text-ink" onClick={() => closeConsole(h)}>
                    <X aria-hidden="true" className="size-3" />
                  </button>
                </span>
              ))}
              {consoles.length > 1 && (
                <button
                  type="button"
                  aria-pressed={split}
                  onClick={() => setSplit((s) => !s)}
                  className="ml-auto inline-flex h-7 cursor-pointer items-center rounded-md border border-line px-2 text-xs text-ink-dim outline-none hover:bg-bg-2 focus-visible:ring-2 focus-visible:ring-info aria-pressed:border-line-2 aria-pressed:bg-bg-2 aria-pressed:text-ink"
                >
                  Side by side
                </button>
              )}
            </div>
            <div className={cn(split && consoles.length > 1 ? "grid gap-2 md:grid-cols-2" : "")}>
              {consoles.map((h) => (
                <ConsolePane key={h} labId={labId} hostname={h} active={(split && consoles.length > 1) || activeConsole === h} onClose={() => closeConsole(h)} />
              ))}
            </div>
          </>
        )}
      </Card>
    </div>
  );

  return (
    <div className="grid min-h-[480px] grid-cols-1 lg:grid-cols-[280px_minmax(0,1fr)]">
      <div className="flex flex-col gap-2 border-b border-line bg-bg-1 p-3 lg:border-b-0 lg:border-r">{building || failedBuild ? buildRail : rail}</div>
      <div className="min-w-0 p-4">{main}</div>
      <UploadDialog
        hostname={uploadFor?.host ?? null}
        file={uploadFor?.file ?? null}
        busy={upload.isPending}
        onClose={() => setUploadFor(null)}
        onSend={(file, directory) => uploadFor && upload.mutate({ host: uploadFor.host, file, directory })}
      />
      <AtomicDrawer labId={labId} hostname={atomicFor} platform={osKind(vms.find((v) => v.hostname === atomicFor)?.os)} onClose={() => setAtomicFor(null)} />
      <ProcessDialog labId={labId} hostname={processesFor} onClose={() => setProcessesFor(null)} />
      <FaultDialog labId={labId} hostname={faultFor} busy={inject.isPending} onClose={() => setFaultFor(null)} onInject={(kind, value, seconds) => faultFor && inject.mutate({ host: faultFor, kind, value, seconds })} />
      <SnapshotDialog labId={labId} hostname={snapshotFor} busy={snap.isPending} onClose={() => setSnapshotFor(null)} onTake={(name) => snapshotFor && snap.mutate({ host: snapshotFor, what: "take", name })} />
      <RestoreDialog
        labId={labId}
        hostname={restoreFor}
        busy={snap.isPending}
        onClose={() => setRestoreFor(null)}
        onRestore={(name) => restoreFor && snap.mutate({ host: restoreFor, what: "restore", name })}
        onDelete={(name) => restoreFor && snap.mutate({ host: restoreFor, what: "delete", name })}
      />
      <RemoveDialog hostname={removeFor} busy={remove.isPending} onClose={() => setRemoveFor(null)} onRemove={() => removeFor && remove.mutate(removeFor)} />
      <DownloadDialog
        hostname={downloadFor}
        onClose={() => setDownloadFor(null)}
        onGet={(path) => {
          if (downloadFor) window.open(api.nodeDownloadUrl(labId, downloadFor, path), "_blank", "noopener");
          setDownloadFor(null);
        }}
      />
    </div>
  );
}
