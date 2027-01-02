"use client";

/**
 * Home: a greeting from the saved profile, real counts from /summary, the canvas you were on,
 * a way to start something new, your labs and a short system list.
 *   GET /api/v1/summary, /settings, /labs, /host/preflight, /health, /templates, /images
 */

import { EnableKvmButton } from "@/components/preflight/EnableKvmButton";
import * as React from "react";
import Link from "next/link";
import { useQueries, useQuery } from "@tanstack/react-query";
import { FileStack, LayoutTemplate, Plus } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { useSaveToServer } from "@/components/dashboard/SaveStateChip";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { StatusBadge } from "@/components/ui/status-badge";
import { Tile } from "@/components/ui/tile";
import { api } from "@/lib/api/client";
import { useSettings, useSummary, useTemplates } from "@/lib/api/hooks";
import { formatSize, useImages } from "@/lib/api/images";
import { fetchLabs, timeAgo } from "@/lib/labs";
import {
  isZone,
  selectSaveState,
  useTopologyStore,
} from "@/lib/store/topology-store";
import { relativeTime } from "@/lib/utils/profile";

interface Lab {
  id: number;
  name: string;
  topology_slug: string;
  provider: string;
  status: string;
  updated_at: string;
}

function greeting(hour: number): string {
  if (hour < 5) return "Good evening";
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

const PROVIDER_NAME: Record<string, string> = {
  virtualbox: "VirtualBox",
  vmware: "VMware",
  docker: "Docker",
  libvirt: "libvirt",
};

function pinnedCount(): number {
  try {
    const raw = window.localStorage.getItem("labforge.pinned-cves");
    const arr = raw ? JSON.parse(raw) : [];
    return Array.isArray(arr) ? arr.length : 0;
  } catch {
    return 0;
  }
}

const SAVE_TEXT = {
  unsaved: "Unsaved changes",
  browser: "Saved in browser",
  server: "Saved to server",
} as const;

const SAVE_NOTE = {
  unsaved: "These edits are not saved anywhere yet.",
  browser: "The server copy is older than what you see.",
  server: "The server has the same copy.",
} as const;

export default function Home(): React.ReactElement {
  const settingsQ = useSettings();
  const summaryQ = useSummary();
  const templatesQ = useTemplates();
  const imagesQ = useImages();
  const labsQ = useQuery<Lab[]>({
    queryKey: ["labs"],
    queryFn: () => fetchLabs<Lab>(),
    refetchInterval: 8000,
  });
  const metricsQ = useQuery({
    queryKey: ["host-metrics-home"],
    queryFn: () => api.hostMetrics(),
    retry: 0,
    refetchInterval: 60_000,
  });
  const hostQ = useQuery({
    queryKey: ["host-preflight-home"],
    queryFn: () => api.preflight(),
    retry: 0,
    refetchInterval: 60_000,
  });
  // Windows guests need more (KVM, a big disk), so they are asked about on their own and
  // shown as a separate row. A computer without KVM is still fine for Linux labs.
  const windowsQ = useQuery({
    queryKey: ["host-preflight-home-windows"],
    queryFn: () => api.preflight({ windowsGuests: 1, memoryMb: 4096 }),
    retry: 0,
    refetchInterval: 60_000,
  });
  const healthQ = useQuery({
    queryKey: ["home-health"],
    queryFn: async () => {
      const s = performance.now();
      const res = await fetch("/api/v1/health", { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      return Math.round(performance.now() - s);
    },
    retry: 0,
    refetchInterval: 30_000,
  });

  const nodes = useTopologyStore((s) => s.nodes);
  const name = useTopologyStore((s) => s.meta.name);
  const saveState = useTopologyStore((s) => selectSaveState(s));
  const savedAt = useTopologyStore((s) => s.serverSavedAt);
  const reset = useTopologyStore((s) => s.reset);
  const save = useSaveToServer();

  const [mounted, setMounted] = React.useState(false);
  const [hour, setHour] = React.useState(12);
  const [pinned, setPinned] = React.useState(0);
  React.useEffect(() => {
    setMounted(true);
    setHour(new Date().getHours());
    setPinned(pinnedCount());
  }, []);

  // Windows machines on the canvas are what make a missing /dev/kvm matter.
  const canvasHasWindows =
    mounted && nodes.some((n) => !isZone(n) && String(n.data.topologyNode?.config?.os ?? "").startsWith("windows"));
  const hosts = mounted ? nodes.filter((n) => !isZone(n)).length : 0;
  const zones = mounted ? nodes.filter((n) => isZone(n)).length : 0;
  const summary = summaryQ.data;
  const labs = (Array.isArray(labsQ.data) ? labsQ.data : []).slice(0, 4);
  // How many machines each lab has, and for a failed one which machine failed (from its build log).
  const labInfo = useQueries({
    queries: labs.map((l) => ({
      queryKey: ["home-lab-info", l.id, l.status],
      queryFn: async () => {
        const topo = await api.getLabTopology(l.id).catch(() => null);
        const machines = topo ? topo.nodes.filter((n) => n.type !== "internet").length : null;
        let failedAt: string | null = null;
        if (l.status === "failed" || l.status === "partial") {
          const ph = await api.buildPhases(l.id).catch(() => null);
          failedAt = Object.entries(ph?.per_vm ?? {}).find(([, v]) => v === "failed")?.[0] ?? null;
        }
        return { machines, failedAt };
      },
      retry: 0,
      staleTime: 30_000,
    })),
  });
  const starters = [...(templatesQ.data ?? [])]
    // Smoke-test templates are build-health fixtures, not labs to start from.
    .filter((t) => !(t.category ?? "").toLowerCase().includes("smoke"))
    .sort(
      (a, b) =>
        (a.difficulty === "beginner" ? 0 : 1) -
        (b.difficulty === "beginner" ? 0 : 1),
    )
    .slice(0, 3);
  const diskUsedMb = (imagesQ.data?.images ?? [])
    .filter((i) => i.status !== "missing")
    .reduce((a, i) => a + i.size_mb, 0);
  const person = settingsQ.data?.profile_name.trim();

  // On a Mac there is no /dev/kvm to fix: Windows machines run in VMware Fusion or UTM instead.
  const onMac = (windowsQ.data?.checks ?? []).some((c) => c.id === "windows_mac");
  const isWindowsCheck = (c: { id: string; status: string }): boolean =>
    c.status !== "ok" && (c.id === "kvm" || c.id === "windows_mac" || c.id === "disk");
  const windowsProblems = (windowsQ.data?.checks ?? []).filter(
    (c) => isWindowsCheck(c) && (c.id !== "windows_mac" || canvasHasWindows),
  );
  const sysRows: Array<{
    id: string;
    label: string;
    state: string;
    text: string;
  }> = [];
  const check = (id: string) => hostQ.data?.checks.find((c) => c.id === id);
  const docker = check("docker");
  const disk = check("disk");
  const vbox = metricsQ.data?.engine.virtualbox_version;
  if (vbox) {
    sysRows.push({
      id: "virtualbox",
      label: "VirtualBox",
      state: "ok",
      text: `Version ${vbox.replace(/r\d+$/, "")}, ready`,
    });
  }
  sysRows.push(
    {
      id: "docker",
      label: "Docker",
      state: docker
        ? docker.status === "ok"
          ? "ok"
          : docker.status === "warn"
            ? "warn"
            : "failed"
        : "unknown",
      text: docker
        ? docker.status === "ok"
          ? "Running"
          : "Needs attention"
        : hostQ.isError
          ? "Not reachable"
          : "Checking",
    },
    {
      id: "api",
      label: "API",
      state: healthQ.isSuccess ? "ok" : healthQ.isError ? "failed" : "unknown",
      text: healthQ.isSuccess
        ? `Healthy, ${healthQ.data} ms`
        : healthQ.isError
          ? "Not answering"
          : "Checking",
    },
    {
      id: "windows",
      label: "Windows guests",
      state: !windowsQ.data || (docker && docker.status !== "ok")
        ? "unknown"
        : windowsQ.data.checks.some(isWindowsCheck)
          ? onMac
            ? canvasHasWindows
              ? "failed"
              : "unknown"
            : canvasHasWindows
              ? "failed"
              : "warn"
          : "ok",
      text: docker && docker.status !== "ok"
        ? "Needs Docker"
        : windowsQ.data
        ? windowsQ.data.checks.some(isWindowsCheck)
          ? onMac
            ? "Use VMware Fusion or UTM"
            : canvasHasWindows
              ? "Not ready"
              : "Not set up (Linux labs are fine)"
          : "Ready"
        : windowsQ.isError
          ? "Not reachable"
          : "Checking",
    },
    {
      id: "disk",
      label: "Disk",
      state: disk
        ? disk.status === "ok"
          ? "ok"
          : disk.status === "warn"
            ? "warn"
            : "failed"
        : "unknown",
      text: disk ? disk.detail : "Checking",
    },
  );

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-6xl space-y-6">
          <div>
            <h1 className="text-xl font-semibold">
              {greeting(hour)}
              {person ? `, ${person}` : ""}
            </h1>
            <p className="text-sm text-muted-foreground">
              Your ranges, your images and what needs attention.
            </p>
          </div>

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile
              label="Labs"
              value={summary?.labs_total ?? "..."}
              hint={summary ? `${summary.labs_running} running` : undefined}
            />
            <Tile
              label="Templates"
              value={summary?.templates ?? "..."}
              hint="ready to use"
            />
            <Tile
              label="Images ready"
              value={
                summary
                  ? `${summary.images_ready} / ${summary.images_total}`
                  : "..."
              }
              hint={
                imagesQ.data?.unavailable
                  ? "image status not available"
                  : diskUsedMb === 0
                    ? "nothing downloaded yet"
                    : `${formatSize(diskUsedMb)} on disk`
              }
            />
            <Tile label="Pinned CVEs" value={pinned} hint="in this browser" />
          </div>

          <div className="grid gap-4 lg:grid-cols-5">
            <section
              className="rounded-xl border border-border bg-card p-5 lg:col-span-3"
              aria-labelledby="home-resume"
            >
              <div className="mb-3 flex items-center gap-2">
                <h2 id="home-resume" className="text-sm font-semibold">
                  Pick up where you left off
                </h2>
                {mounted && saveState !== "empty" && (
                  <Chip>{SAVE_TEXT[saveState]}</Chip>
                )}
              </div>
              {!mounted || saveState === "empty" ? (
                <>
                  <div className="text-base font-medium">Untitled lab</div>
                  <p className="mt-1 text-sm text-muted-foreground">
                    Nothing on the canvas yet.
                  </p>
                  <div className="mt-4">
                    <Button asChild>
                      <Link href="/build">Open canvas</Link>
                    </Button>
                  </div>
                </>
              ) : (
                <>
                  <div className="text-base font-medium">
                    {name || "Untitled lab"}
                  </div>
                  <p className="mt-1 text-sm text-muted-foreground">
                    {hosts} {hosts === 1 ? "machine" : "machines"}, {zones}{" "}
                    {zones === 1 ? "zone" : "zones"}.{" "}
                    {saveState === "server" && savedAt
                      ? `Saved ${relativeTime(savedAt)}. `
                      : ""}
                    {SAVE_NOTE[saveState]}
                  </p>
                  <div className="mt-4 flex gap-2">
                    <Button asChild>
                      <Link href="/build">Open canvas</Link>
                    </Button>
                    {saveState !== "server" && (
                      <Button
                        variant="outline"
                        disabled={save.isPending}
                        onClick={() => save.mutate()}
                      >
                        {save.isPending ? "Saving" : "Save to server"}
                      </Button>
                    )}
                  </div>
                </>
              )}
            </section>

            <section
              className="rounded-xl border border-border bg-card p-5 lg:col-span-2"
              aria-labelledby="home-new"
            >
              <h2 id="home-new" className="mb-3 text-sm font-semibold">
                Start something new
              </h2>
              <ul className="space-y-1.5 text-sm">
                <li>
                  <Link
                    href="/build"
                    onClick={() => {
                      if (
                        hosts > 0 &&
                        !window.confirm(
                          "Start a blank canvas? The current canvas stays in your browser only until you replace it.",
                        )
                      )
                        return;
                      if (hosts > 0) reset();
                    }}
                    className="flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-muted"
                  >
                    <Plus className="h-4 w-4" aria-hidden="true" /> Blank canvas
                  </Link>
                </li>
                <li>
                  <Link
                    href="/templates"
                    className="flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-muted"
                  >
                    <LayoutTemplate className="h-4 w-4" aria-hidden="true" />{" "}
                    From a template
                  </Link>
                </li>
                {starters.map((t) => (
                  <li key={t.id}>
                    <Link
                      href={`/build?template=${encodeURIComponent(t.id)}`}
                      className="flex items-center gap-2 rounded-md px-2 py-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                    >
                      <FileStack className="h-4 w-4" aria-hidden="true" />{" "}
                      <span className="truncate">{t.name}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          <div className="grid gap-4 lg:grid-cols-5">
            <section
              className="rounded-xl border border-border bg-card p-5 lg:col-span-3"
              aria-labelledby="home-labs"
            >
              <div className="mb-3 flex items-center">
                <h2 id="home-labs" className="text-sm font-semibold">
                  Labs
                </h2>
                <Link
                  href="/labs"
                  className="ml-auto text-xs text-muted-foreground underline"
                >
                  See all
                </Link>
              </div>
              {labs.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {labsQ.isError && !labsQ.data
                    ? "Could not load your labs. LabForge's engine did not answer."
                    : "No labs yet. Build one from the canvas."}
                </p>
              ) : (
                <ul className="divide-y divide-border">
                  {labs.map((l, i) => {
                    const info = labInfo[i]?.data;
                    const detail =
                      l.status === "failed" || l.status === "partial"
                        ? info?.failedAt
                          ? `Failed at ${info.failedAt}`
                          : `Changed ${timeAgo(l.updated_at)}`
                        : `${PROVIDER_NAME[l.provider] ?? l.provider}${
                            info?.machines != null
                              ? ` · ${info.machines} ${info.machines === 1 ? "machine" : "machines"}`
                              : ""
                          }`;
                    return (
                    <li key={l.id} className="flex items-center gap-3 py-2.5">
                      <div className="min-w-0 flex-1">
                        <Link
                          href={`/labs/${l.id}`}
                          className="block truncate text-sm font-medium hover:underline"
                        >
                          {l.name}
                        </Link>
                        <div className="text-xs text-muted-foreground">{detail}</div>
                      </div>
                      <StatusBadge state={l.status} size="sm" />
                      <Button asChild variant="outline" size="sm">
                        <Link href={`/monitor/${l.id}`}>Monitor</Link>
                      </Button>
                    </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section
              className="rounded-xl border border-border bg-card p-5 lg:col-span-2"
              aria-labelledby="home-system"
            >
              <div className="mb-3 flex items-center">
                <h2 id="home-system" className="text-sm font-semibold">
                  System
                </h2>
                <Link
                  href="/doctor"
                  className="ml-auto text-xs text-muted-foreground underline"
                >
                  Full check
                </Link>
              </div>
              <ul className="space-y-2.5 text-sm">
                {sysRows.map((r) => (
                  <li key={r.id} className="flex items-center gap-3">
                    <span className="flex-1">{r.label}</span>
                    <span
                      className="max-w-44 truncate text-xs text-muted-foreground"
                      title={r.text}
                    >
                      {r.text}
                    </span>
                    <StatusBadge
                      state={r.state}
                      label={
                        r.state === "ok"
                          ? "OK"
                          : r.id === "windows" && r.state === "failed"
                            ? "Not ready"
                            : undefined
                      }
                      size="sm"
                    />
                  </li>
                ))}
              </ul>
              {disk && disk.status !== "ok" && (
                <Callout
                  tone={disk.status === "warn" ? "warn" : "bad"}
                  title="Disk space is tight"
                  className="mt-3"
                >
                  {disk.detail}.{disk.fix ? ` ${disk.fix}` : ""}
                </Callout>
              )}
              {windowsProblems.map((c) => (
                <div key={c.id} className="mt-3 text-xs">
                  <div className="font-medium">{c.title}</div>
                  <div className="text-muted-foreground">{c.detail}</div>
                  {c.fix && (
                    <div>
                      <b>Fix:</b> {c.fix}
                    </div>
                  )}
                  {c.id === "kvm" && c.status === "fail" && <EnableKvmButton className="mt-2" />}
                </div>
              ))}
            </section>
          </div>
        </div>
      </div>
    </>
  );
}
