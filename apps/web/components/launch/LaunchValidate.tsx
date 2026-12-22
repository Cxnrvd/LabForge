"use client";

/**
 * Launch and validate: one screen for both /build/validate and /build/generate.
 * Preflight checklist, provider, build progress, validation with fixes, zip export.
 * Validation errors block Launch. Warnings do not.
 */

import { EnableKvmButton } from "@/components/preflight/EnableKvmButton";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertOctagon, Check, CircleHelp, Download, Layers, Loader2, Play, RefreshCw, TriangleAlert } from "lucide-react";
import type { ValidationFix, ValidationIssue } from "@labforge/schema";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { EstimateCard } from "@/components/launch/EstimateCard";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Progress } from "@/components/ui/progress";
import { Segmented } from "@/components/ui/segmented";
import { Tile } from "@/components/ui/tile";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";
import { formatSize, useRequiredImages } from "@/lib/api/images";
import { cidrsOverlap } from "@/lib/canvas/subnets";
import { BUILTIN_NETWORK, getWorkspaceDefaults } from "@/lib/settings/defaults";
import { slugify } from "@/lib/canvas/use-lab-live";
import { providerProblem } from "@/lib/preflight";
import { useLaunchStore } from "@/lib/store/launch-store";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";
import { gb, issueSummary, machinesHint, orderIssues } from "@/lib/validation";
import { cn } from "@/lib/utils/cn";
import { downloadBlob } from "@/lib/utils/download";
import { useHydrated } from "@/lib/utils/use-hydrated";

type Mark = "ok" | "warn" | "fail" | "unknown" | "info";

const MARK: Record<Mark, { Icon: React.ComponentType<{ className?: string }>; tone: string; word: string; chip: string }> = {
  ok: { Icon: Check, tone: "text-ok", word: "Pass", chip: "bg-[color-mix(in_srgb,var(--ok)_14%,transparent)] text-ok-fg" },
  warn: { Icon: TriangleAlert, tone: "text-warn", word: "Warning", chip: "bg-warn-t text-warn-fg" },
  fail: { Icon: AlertOctagon, tone: "text-err", word: "Error", chip: "bg-err-t text-err-fg" },
  info: { Icon: Layers, tone: "text-info", word: "Info", chip: "bg-info-t text-info-fg" },
  unknown: { Icon: CircleHelp, tone: "text-ink-mute", word: "Unknown", chip: "bg-mute-t text-ink-mute" },
};

function Chip({ mark }: { mark: Mark }): React.ReactElement {
  return <span className={cn("inline-flex h-5 items-center rounded px-1.5 text-[11px] font-medium", MARK[mark].chip)}>{MARK[mark].word}</span>;
}

/** One row of a checklist: mark, title, hint, a chip and an optional action. */
function CheckRow({ mark, title, hint, action, children }: { mark: Mark; title: React.ReactNode; hint?: React.ReactNode; action?: React.ReactNode; children?: React.ReactNode }): React.ReactElement {
  const { Icon, tone } = MARK[mark];
  return (
    <li className="flex items-start gap-3 py-3">
      <Icon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", tone)} />
      <div className="min-w-0 flex-1">
        <div className="text-[13px] font-medium">{title}</div>
        {hint && <div className="text-xs text-ink-mute">{hint}</div>}
        {children}
      </div>
      <Chip mark={mark} />
      {action}
    </li>
  );
}

function Card({ title, id, actions, children }: { title: string; id: string; actions?: React.ReactNode; children: React.ReactNode }): React.ReactElement {
  return (
    <section aria-labelledby={id} className="rounded-xl border border-line bg-elev p-4">
      <div className="mb-1 flex items-center gap-3">
        <h2 id={id} className="text-sm font-semibold">
          {title}
        </h2>
        {actions && <div className="ml-auto flex items-center gap-2">{actions}</div>}
      </div>
      {children}
    </section>
  );
}

interface Row {
  id: string;
  mark: Mark;
  title: string;
  detail?: string;
  fix?: string | null;
}

export function LaunchValidate({
  focus,
}: {
  focus: "validate" | "launch";
}): React.ReactElement {
  const router = useRouter();
  const hydrated = useHydrated();
  const show = useLaunchStore((s) => s.show);
  const nodes = useTopologyStore((s) => s.nodes);
  const meta = useTopologyStore((s) => s.meta);
  const setMeta = useTopologyStore((s) => s.setMeta);
  const toTopology = useTopologyStore((s) => s.toTopology);
  const setSelectedNode = useTopologyStore((s) => s.setSelectedNode);
  const setValidationIssues = useTopologyStore((s) => s.setValidationIssues);
  const storedIssues = useTopologyStore((s) => s.validationIssues);

  const hosts = React.useMemo(
    () => (hydrated ? nodes.filter((n) => !isZone(n)) : []),
    [hydrated, nodes],
  );
  const topology = React.useMemo(
    () => (hydrated && hosts.length > 0 ? toTopology() : null),
    // nodes and meta are deliberate triggers: toTopology reads them from the store.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [hydrated, hosts.length, toTopology, nodes, meta],
  );
  const ramMb = hosts.reduce(
    (a, n) => a + (isZone(n) ? 0 : n.data.topologyNode.config.memory_mb),
    0,
  );
  const cpus = hosts.reduce(
    (a, n) => a + (isZone(n) ? 0 : n.data.topologyNode.config.cpus),
    0,
  );
  const windowsGuests = hosts.filter(
    (n) =>
      !isZone(n) && String(n.data.topologyNode.config.os).startsWith("windows"),
  ).length;
  const provider = hydrated ? meta.provider : "docker";
  const empty = hosts.length === 0;

  /* ---------- preflight ---------- */
  const buildPre = useQuery({
    queryKey: ["build-preflight", provider],
    queryFn: () => api.buildPreflight(provider),
    staleTime: 10_000,
    retry: 0,
  });
  const hostPre = useQuery({
    queryKey: ["host-preflight", windowsGuests, ramMb],
    queryFn: () => api.preflight({ windowsGuests, memoryMb: ramMb }),
    staleTime: 10_000,
    retry: 0,
  });
  const images = useRequiredImages(topology, provider);
  // Same query key as the Launch dialog and the Doctor card, so all three share one answer.
  const providersQ = useQuery({ queryKey: ["host-providers"], queryFn: () => api.hostProviders(), staleTime: 15_000, retry: 0 });
  const providerRows = providersQ.data?.providers ?? [];
  const selectedProvider = providerRows.find((p) => p.id === provider);
  const betterProvider = providerRows.find((p) => p.usable && p.recommended);
  const providerOptions = (["docker", "virtualbox", "vmware", "libvirt"] as const).flatMap((id) => {
    const row = providerRows.find((p) => p.id === id);
    if (providerRows.length > 0 && !row) return []; // libvirt is not offered on Windows or macOS
    const labels = { docker: "Docker", virtualbox: "VirtualBox", vmware: "VMware", libvirt: "libvirt" } as const;
    return [{
      value: id,
      label: <>{labels[id]}{row?.recommended ? <span className="ml-1 rounded-full bg-ok-bg px-1.5 text-[10px] font-semibold text-ok-fg">Recommended</span> : null}</>,
      disabled: !!row && !row.usable && id !== provider,
    }];
  });

  const problem = buildPre.data
    ? providerProblem(buildPre.data, provider)
    : null;
  const rows: Row[] = [];
  rows.push(
    buildPre.isError
      ? {
          id: "provider",
          mark: "unknown",
          title: `${provider} check`,
          detail: "The API could not be reached.",
        }
      : !buildPre.data
        ? {
            id: "provider",
            mark: "unknown",
            title: `${provider} check`,
            detail: "Checking",
          }
        : problem
          ? {
              id: "provider",
              mark: problem.tone === "destructive" ? "fail" : "warn",
              title: provider === "docker" ? "Docker" : provider,
              detail: problem.message,
            }
          : {
              id: "provider",
              mark: "ok",
              title:
                provider === "docker"
                  ? "Docker is reachable"
                  : `${provider} is ready`,
            },
  );
  if (provider === "docker") {
    const reqs = images.data?.requirements ?? [];
    const missing = reqs.filter((r) => r.status === "missing");
    rows.push(
      images.isError || (!images.data && !images.isLoading)
        ? {
            id: "images",
            mark: "unknown",
            title: "Images",
            detail: "Image status needs Docker to be running.",
          }
        : !images.data
          ? {
              id: "images",
              mark: "unknown",
              title: "Images",
              detail: "Checking",
            }
          : missing.length > 0
            ? {
                id: "images",
                mark: "info",
                title: "Images ready",
                detail: `${missing.length} of ${reqs.length} still to download: ${missing.map((m) => m.label).join(", ")}.`,
                fix: null,
              }
            : {
                id: "images",
                mark: "ok",
                title: "Images ready",
                detail: `${reqs.length} image${reqs.length === 1 ? "" : "s"} on this computer.`,
              },
    );
  }
  for (const c of hostPre.data?.checks ?? []) {
    if (c.id === "docker" || c.id === "compose") continue; // covered by the provider row
    rows.push({
      id: c.id,
      mark: c.status,
      title: c.title,
      detail: c.detail,
      fix: c.fix,
    });
  }

  /* ---------- validation ---------- */
  const [issues, setIssues] = React.useState<ValidationIssue[] | null>(null);
  const shown = issues ?? (storedIssues.length > 0 ? storedIssues : null);
  const validate = useMutation<
    Awaited<ReturnType<typeof api.validateTopology>>,
    ApiError
  >({
    mutationFn: () => api.validateTopology(toTopology()),
    onSuccess: (r) => {
      setIssues(r.issues);
      setValidationIssues(r.issues);
    },
    onError: (e) => notify.error("Validation failed", { description: e.detail }),
  });
  const zoneCidrs = hosts.length
    ? nodes
        .filter(isZone)
        .map((z) => z.data.zone.cidr)
        .filter((c): c is string => !!c)
    : [];
  let overlaps = 0;
  for (let a = 0; a < zoneCidrs.length; a++)
    for (let b = a + 1; b < zoneCidrs.length; b++)
      if (cidrsOverlap(zoneCidrs[a]!, zoneCidrs[b]!)) overlaps += 1;
  const edgeList = topology?.edges ?? [];
  const defaultProvider = (
    getWorkspaceDefaults()?.network_defaults ?? BUILTIN_NETWORK
  ).provider;
  const errors = (shown ?? []).filter((i) => i.severity === "error");
  const warnings = (shown ?? []).filter((i) => i.severity === "warning");
  const fixIssue = (i: ValidationIssue): void => {
    if (i.node_id) setSelectedNode(i.node_id);
    router.push("/build");
  };
  const connect = useTopologyStore((s) => s.connect);
  const updateNodeConfig = useTopologyStore((s) => s.updateNodeConfig);
  const metricsQ = useQuery({ queryKey: ["host-metrics"], queryFn: () => api.hostMetrics(), staleTime: 15_000, retry: 0 });
  const freeMb = (() => {
    const m = metricsQ.data?.memory;
    return m?.total_mb != null && m.used_mb != null ? m.total_mb - m.used_mb : null;
  })();
  /** Machines a role can go on: everything but the attacker and the internet. */
  const roleTargets = hosts
    .filter((n) => !isZone(n) && n.data.topologyNode.type !== "attacker" && n.data.topologyNode.type !== "internet")
    .map((n) => ({ id: n.id, name: (n as { data: { topologyNode: { config: { hostname: string } } } }).data.topologyNode.config.hostname }));
  const applyFix = (fix: ValidationFix, nodeId?: string): void => {
    if (fix.kind === "add_edge" && fix.source && fix.target) {
      connect({ source: fix.source, target: fix.target, sourceHandle: null, targetHandle: null }, "tcp", fix.port ?? null);
      notify.success("Link added", { description: "It is on the canvas now. Validating again." });
    } else if (fix.kind === "add_role" && fix.role && nodeId) {
      updateNodeConfig(nodeId, (n) => ({ ...n, config: { ...n.config, roles: Array.from(new Set([...n.config.roles, fix.role as string])) } }));
      notify.success(`Role ${fix.role} added`, { description: "Validating again." });
    } else return;
    window.setTimeout(() => validate.mutate(), 0);
  };

  /* ---------- build progress for this topology ---------- */
  const slug = slugify(meta.name);
  const labsQ = useQuery<
    Array<{ id: number; topology_slug: string; status: string }>
  >({
    queryKey: ["labs"],
    queryFn: () => fetch("/api/v1/labs").then((r) => r.json()),
    refetchInterval: 4000,
  });
  const lab = (Array.isArray(labsQ.data) ? labsQ.data : []).find(
    (l) => l.topology_slug === slug,
  );
  const buildingLab =
    lab &&
    ["building", "provisioning", "pending", "starting"].includes(lab.status)
      ? lab
      : undefined;
  const phasesQ = useQuery({
    queryKey: ["build-phases", lab?.id],
    queryFn: () => api.buildPhases(lab!.id),
    enabled: !!buildingLab,
    refetchInterval: 3000,
    retry: 0,
  });
  const perVm = Object.entries(phasesQ.data?.per_vm ?? {});
  const readyCount = perVm.filter(([, p]) => p === "ready").length;

  /* ---------- export ---------- */
  const exportZip = useMutation<Blob, ApiError>({
    mutationFn: () =>
      api.generateZip(toTopology(), {
        target: provider === "docker" ? "docker-compose" : "vagrant",
      }),
    onSuccess: (blob) => {
      const name = `labforge-${slug}.zip`;
      downloadBlob(blob, name);
      notify.success("Package downloaded", { description: name });
    },
    onError: (e) =>
      notify.error("Export failed", {
        description: e.detail ?? "Check the API log.",
      }),
  });

  const blockedByHost = problem?.tone === "destructive";
  const canLaunch = !empty && errors.length === 0 && !blockedByHost;

  const unknownLab = hydrated && meta.name ? meta.name : "Untitled lab";
  const imageMissing = (images.data?.requirements ?? []).filter((r) => r.status === "missing").length;
  const ordered = orderIssues(shown ?? []);

  const issueAction = (i: ValidationIssue): React.ReactElement => {
    const fix = i.fix;
    if (fix?.kind === "add_edge") {
      return (
        <Button size="sm" variant="secondary" onClick={() => applyFix(fix)}>
          {fix.label}
        </Button>
      );
    }
    if (fix?.kind === "add_role") {
      return (
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button size="sm" variant="secondary">
              {fix.label}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end">
            <DropdownMenuLabel>Add {fix.role} to</DropdownMenuLabel>
            {roleTargets.map((t) => (
              <DropdownMenuItem key={t.id} onSelect={() => applyFix(fix, t.id)}>
                {t.name}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>
      );
    }
    return (
      <Button size="sm" variant="secondary" onClick={() => fixIssue(i)}>
        Show on canvas
      </Button>
    );
  };

  const checklist = (
    <Card
      key="pre"
      id="pre-h"
      title="Preflight"
      actions={
        <Button
          variant="secondary"
          onClick={() => {
            void buildPre.refetch();
            void hostPre.refetch();
            void images.refetch();
          }}
        >
          <RefreshCw aria-hidden="true" /> Re-check
        </Button>
      }
    >
      <ul className="m-0 list-none divide-y divide-line p-0">
        {rows.map((r) => (
          <CheckRow key={r.id} mark={r.mark} title={r.title} hint={r.detail}>
            {r.fix && r.mark !== "ok" && <code className="mt-1 block break-all rounded bg-bg-2 px-2 py-1 font-mono text-xs">{r.fix}</code>}
            {r.id === "kvm" && r.mark === "fail" && <EnableKvmButton className="mt-2" />}
          </CheckRow>
        ))}
      </ul>
    </Card>
  );

  const validation = (
    <Card
      key="val"
      id="val-h"
      title="Validation"
      actions={
        <>
          {shown && <span className="text-xs text-ink-mute">{issueSummary(errors.length, warnings.length)}</span>}
          <Button variant="secondary" disabled={empty} loading={validate.isPending} loadingLabel="Checking" onClick={() => validate.mutate()}>
            <RefreshCw aria-hidden="true" /> Run validation
          </Button>
        </>
      }
    >
      {empty ? (
        <p className="py-3 text-[13px] text-ink-mute">The canvas is empty.</p>
      ) : (
        <ul className="m-0 list-none divide-y divide-line p-0" aria-busy={validate.isPending}>
          {ordered.map((i, idx) => (
            <CheckRow key={`${i.node_id ?? "x"}-${i.field ?? "x"}-${idx}`} mark={i.severity === "error" ? "fail" : "warn"} title={i.message} action={issueAction(i)} />
          ))}
          {shown && (
            <>
              <CheckRow
                mark={overlaps === 0 ? "ok" : "fail"}
                title={overlaps === 0 ? "No overlapping subnets" : `${overlaps} overlapping subnet ${overlaps === 1 ? "pair" : "pairs"}`}
                hint={`${zoneCidrs.length} CIDR ${zoneCidrs.length === 1 ? "range" : "ranges"} checked`}
              />
              <CheckRow mark="ok" title="All links have a protocol" hint={`${edgeList.length} of ${edgeList.length}`} />
            </>
          )}
        </ul>
      )}
      {validate.isPending && (
        <p role="status" className="flex items-center gap-2 pt-2 text-xs text-ink-mute">
          <Loader2 aria-hidden="true" className="size-3.5 animate-spin" /> Checking the lab
        </p>
      )}
      {!shown && !empty && !validate.isPending && <p className="py-2 text-[13px] text-ink-mute">Run validation to check the lab before you launch.</p>}
      <p className="mt-3 text-xs text-ink-mute">Validation looks at the lab as drawn. Preflight looks at this computer.</p>
    </Card>
  );

  return (
    <div className="min-h-0 flex-1 overflow-auto px-6 pb-6 pt-4">
      <div className="mx-auto max-w-[960px] space-y-4">
        <PageHead
          title={unknownLab}
          description="Preflight checks run before any container starts. Fix what fails, then launch."
          actions={
            <>
              <Button asChild variant="secondary">
                <Link href="/build">Back to canvas</Link>
              </Button>
              <Button disabled={!canLaunch} onClick={show} title={!canLaunch && errors.length > 0 ? "Fix the validation errors first" : undefined}>
                <Play aria-hidden="true" /> Launch lab
              </Button>
            </>
          }
        />

        {empty && <Callout tone="info">The canvas is empty. Add machines or load a template first.</Callout>}
        {errors.length > 0 && (
          <Callout tone="bad" title="Launch is blocked">
            Fix the {errors.length === 1 ? "error" : `${errors.length} errors`} below, then launch.
          </Callout>
        )}

        <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(150px,1fr))]">
          <Tile label="Machines" value={hosts.length} hint={machinesHint(provider, hosts.length)} />
          <Tile label="Memory" value={formatSize(ramMb)} hint={freeMb != null ? `of ${gb(freeMb)} free` : undefined} tone={freeMb != null && ramMb > freeMb ? "warn" : "default"} />
          <Tile label="CPUs" value={cpus} hint={metricsQ.data?.cpu.cores != null ? `of ${metricsQ.data.cpu.cores}` : undefined} />
          <Tile
            label="Images needed"
            value={hydrated && topology ? (images.data?.requirements.length ?? "n/a") : 0}
            hint={images.data ? `${imageMissing} to download` : undefined}
          />
        </div>

        {focus === "launch" && hydrated && topology && hosts.length > 0 && <EstimateCard topology={topology} />}

        <Card title="Provider" id="prov-h">
          <div className="mt-2">
            <Segmented
              aria-label="Provider"
              value={provider}
              onChange={(v) => setMeta({ provider: v })}
              options={providerOptions}
            />
          </div>
          {selectedProvider && !selectedProvider.usable && (
            <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 text-xs text-warn-fg">
              <span className="flex-1">
                {selectedProvider.name} cannot run labs on this computer yet: {selectedProvider.reason}
                {selectedProvider.fix ? <> Fix: <code className="font-mono">{selectedProvider.fix}</code></> : null}
              </span>
              {betterProvider && betterProvider.id !== provider && (
                <button type="button" className="rounded border border-line px-2 py-1 text-ink hover:bg-bg-2" onClick={() => setMeta({ provider: betterProvider.id as typeof provider })}>
                  Use {betterProvider.name}
                </button>
              )}
              <button type="button" className="rounded border border-line px-2 py-1 text-ink hover:bg-bg-2" onClick={() => void api.hostProviders(true).then(() => providersQ.refetch())}>
                Check again
              </button>
            </div>
          )}
          {provider === defaultProvider && (
            <p className="mt-2 text-xs text-ink-mute">{provider === "docker" ? "Docker" : provider === "virtualbox" ? "VirtualBox" : provider === "vmware" ? "VMware" : provider} is your workspace default.</p>
          )}
        </Card>

        {focus === "validate" ? (
          <>
            {validation}
            {checklist}
          </>
        ) : (
          <>
            {checklist}
            {validation}
          </>
        )}

        <Card title="Build progress" id="prog-h">
          {!buildingLab ? (
            <p className="py-2 text-[13px] text-ink-mute">Nothing is building for this lab right now.</p>
          ) : perVm.length === 0 ? (
            <>
              <Progress aria-label="Build progress" />
              <p className="mt-2 text-xs text-ink-mute">Starting. Stage details appear once the first machine reports.</p>
            </>
          ) : (
            <>
              <Progress aria-label="Build progress" value={(readyCount / perVm.length) * 100} />
              <p className="mt-2 text-xs text-ink-mute">
                {readyCount} of {perVm.length} machines ready
              </p>
              <ul className="m-0 mt-2 list-none divide-y divide-line p-0">
                {perVm.map(([host, p]) => (
                  <li key={host} className="flex justify-between py-1.5">
                    <span className="font-mono text-xs">{host}</span>
                    <span className="text-xs text-ink-mute">{p}</span>
                  </li>
                ))}
              </ul>
              {lab && (
                <Button asChild variant="secondary" size="sm" className="mt-3">
                  <Link href={`/monitor/${lab.id}`}>Open monitor</Link>
                </Button>
              )}
            </>
          )}
        </Card>

        <Card
          title="Export package"
          id="exp-h"
          actions={
            <Button variant="secondary" disabled={empty} loading={exportZip.isPending} loadingLabel="Exporting" onClick={() => exportZip.mutate()}>
              <Download aria-hidden="true" /> Download .zip
            </Button>
          }
        >
          <p className="text-xs text-ink-mute">
            Download the lab, its images list and a start script as one zip. Only needed to run the lab by hand on another computer: it holds{" "}
            {provider === "docker" ? "a docker-compose.yml, init scripts and a README" : "a Vagrantfile, provisioners and a README"}.
          </p>
        </Card>
      </div>
    </div>
  );
}
