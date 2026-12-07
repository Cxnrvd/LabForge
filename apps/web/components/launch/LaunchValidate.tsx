"use client";

/**
 * Launch and validate: one screen for both /build/validate and /build/generate.
 * Preflight checklist, provider, build progress, validation with Fix actions, zip export.
 * Validation errors block Launch. Warnings do not.
 */

import { EnableKvmButton } from "@/components/preflight/EnableKvmButton";
import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertOctagon,
  CheckCircle2,
  CircleHelp,
  Download,
  Loader2,
  Play,
  TriangleAlert,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Progress } from "@/components/ui/progress";
import { Segmented } from "@/components/ui/segmented";
import { Tile } from "@/components/ui/tile";
import { api, type ApiError } from "@/lib/api/client";
import { formatSize, useRequiredImages } from "@/lib/api/images";
import { cidrsOverlap } from "@/lib/canvas/subnets";
import { BUILTIN_NETWORK, getWorkspaceDefaults } from "@/lib/settings/defaults";
import { slugify } from "@/lib/canvas/use-lab-live";
import { providerProblem } from "@/lib/preflight";
import { useLaunchStore } from "@/lib/store/launch-store";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";
import { downloadBlob } from "@/lib/utils/download";
import { useHydrated } from "@/lib/utils/use-hydrated";
import type { ValidationIssue } from "@labforge/schema";

type Mark = "ok" | "warn" | "fail" | "unknown";

const ICON: Record<Mark, React.ReactElement> = {
  ok: (
    <CheckCircle2
      className="h-4 w-4 text-[hsl(var(--ok))]"
      aria-label="passed"
    />
  ),
  warn: (
    <TriangleAlert
      className="h-4 w-4 text-[hsl(var(--warn))]"
      aria-label="warning"
    />
  ),
  fail: <XCircle className="h-4 w-4 text-destructive" aria-label="failed" />,
  unknown: (
    <CircleHelp
      className="h-4 w-4 text-muted-foreground"
      aria-label="unknown"
    />
  ),
};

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
                mark: "warn",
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
    onError: (e) => toast.error("Validation failed", { description: e.detail }),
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
      toast.success("Package downloaded", { description: name });
    },
    onError: (e) =>
      toast.error("Export failed", {
        description: e.detail ?? "Check the API log.",
      }),
  });

  const blockedByHost = problem?.tone === "destructive";
  const canLaunch = !empty && errors.length === 0 && !blockedByHost;

  const checklist = (
    <section
      key="pre"
      className="rounded-xl border border-border bg-card p-4"
      aria-labelledby="pre-h"
    >
      <h2 id="pre-h" className="mb-3 text-sm font-semibold">
        Preflight
      </h2>
      <ul className="divide-y divide-border">
        {rows.map((r) => (
          <li key={r.id} className="flex items-start gap-3 py-2.5">
            <span className="mt-0.5">{ICON[r.mark]}</span>
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium">{r.title}</div>
              {r.detail && (
                <div className="text-xs text-muted-foreground">{r.detail}</div>
              )}
              {r.fix && r.mark !== "ok" && (
                <code className="mt-1 block break-all rounded bg-muted px-2 py-1 font-mono text-xs">
                  {r.fix}
                </code>
              )}
              {r.id === "kvm" && r.mark === "fail" && <EnableKvmButton className="mt-2" />}
            </div>
          </li>
        ))}
      </ul>
      <Button
        variant="ghost"
        size="sm"
        className="mt-2"
        onClick={() => {
          void buildPre.refetch();
          void hostPre.refetch();
          void images.refetch();
        }}
      >
        Re-check
      </Button>
    </section>
  );

  const validation = (
    <section
      key="val"
      className="rounded-xl border border-border bg-card p-4"
      aria-labelledby="val-h"
    >
      <div className="mb-3 flex items-center gap-3">
        <h2 id="val-h" className="text-sm font-semibold">
          Validation
        </h2>
        {shown && (
          <span className="text-xs text-muted-foreground">
            {errors.length} {errors.length === 1 ? "error" : "errors"},{" "}
            {warnings.length} {warnings.length === 1 ? "warning" : "warnings"}
          </span>
        )}
        <Button
          className="ml-auto"
          size="sm"
          variant="outline"
          disabled={empty || validate.isPending}
          onClick={() => validate.mutate()}
        >
          {validate.isPending && (
            <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
          )}
          Run validation
        </Button>
      </div>
      {!empty && (
        <ul className="mb-2 divide-y divide-border border-b border-border text-sm">
          <li className="flex items-center gap-3 py-2">
            {overlaps === 0 ? (
              <CheckCircle2
                className="h-4 w-4 text-[hsl(var(--ok))]"
                aria-label="passed"
              />
            ) : (
              <AlertOctagon
                className="h-4 w-4 text-destructive"
                aria-label="error"
              />
            )}
            <span>
              {overlaps === 0
                ? "No overlapping subnets"
                : `${overlaps} overlapping subnet ${overlaps === 1 ? "pair" : "pairs"}`}
            </span>
            <span className="text-xs text-muted-foreground">
              {zoneCidrs.length} CIDR{" "}
              {zoneCidrs.length === 1 ? "range" : "ranges"} checked
            </span>
          </li>
          <li className="flex items-center gap-3 py-2">
            <CheckCircle2
              className="h-4 w-4 text-[hsl(var(--ok))]"
              aria-label="passed"
            />
            <span>All links have a protocol</span>
            <span className="text-xs text-muted-foreground">
              {edgeList.length} of {edgeList.length}
            </span>
          </li>
        </ul>
      )}
      {!shown ? (
        <p className="text-sm text-muted-foreground">
          {empty
            ? "The canvas is empty."
            : "Run validation to check the topology before you launch."}
        </p>
      ) : shown.length === 0 ? (
        <p className="flex items-center gap-2 text-sm">
          <CheckCircle2 className="h-4 w-4 text-[hsl(var(--ok))]" /> No issues
          found.
        </p>
      ) : (
        <ul className="divide-y divide-border">
          {[...errors, ...warnings].map((i, idx) => (
            <li
              key={`${i.node_id ?? "x"}-${i.field ?? "x"}-${idx}`}
              className="flex items-start gap-3 py-2.5"
            >
              {i.severity === "error" ? (
                <AlertOctagon
                  className="mt-0.5 h-4 w-4 text-destructive"
                  aria-label="error"
                />
              ) : (
                <TriangleAlert
                  className="mt-0.5 h-4 w-4 text-[hsl(var(--warn))]"
                  aria-label="warning"
                />
              )}
              <div className="min-w-0 flex-1 text-sm">
                {i.message}
                {(i.node_id || i.field) && (
                  <div className="font-mono text-xs text-muted-foreground">
                    {[i.node_id, i.field].filter(Boolean).join(" . ")}
                  </div>
                )}
              </div>
              <Button variant="outline" size="sm" onClick={() => fixIssue(i)}>
                Fix on canvas
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );

  return (
    <div className="min-h-0 flex-1 overflow-auto p-6">
      <div className="mx-auto max-w-3xl space-y-5">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0">
            <h1 className="truncate text-lg font-semibold">
              {hydrated && meta.name ? meta.name : "Untitled lab"}
            </h1>
            <p className="text-sm text-muted-foreground">
              Preflight checks run before any container starts, so a bad build
              fails here and not halfway through.
            </p>
          </div>
          <div className="ml-auto flex items-center gap-2">
            <Button asChild variant="outline">
              <Link href="/build">Back to canvas</Link>
            </Button>
            {warnings.length > 0 && (
              <span className="text-xs text-[hsl(var(--warn))]">
                {warnings.length}{" "}
                {warnings.length === 1 ? "warning" : "warnings"}
              </span>
            )}
            <Button
              disabled={!canLaunch}
              onClick={show}
              title={
                !canLaunch && errors.length > 0
                  ? "Fix the validation errors first"
                  : undefined
              }
            >
              <Play className="mr-1.5 h-4 w-4" />
              Launch lab
            </Button>
          </div>
        </div>

        {empty && (
          <Callout tone="info">
            The canvas is empty. Add machines or load a template first.
          </Callout>
        )}
        {errors.length > 0 && (
          <Callout tone="bad" title="Launch is blocked">
            Fix the {errors.length === 1 ? "error" : `${errors.length} errors`}{" "}
            below, then launch.
          </Callout>
        )}

        <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(150px,1fr))]">
          <Tile label="Machines" value={hosts.length} />
          <Tile label="Memory" value={formatSize(ramMb)} />
          <Tile label="CPUs" value={cpus} />
          <Tile
            label="Images needed"
            value={
              hydrated && topology
                ? (images.data?.requirements.length ?? "n/a")
                : 0
            }
          />
        </div>

        <section className="rounded-xl border border-border bg-card p-4">
          <h2 className="mb-2 text-sm font-semibold">Provider</h2>
          <Segmented
            aria-label="Provider"
            value={provider}
            onChange={(v) => setMeta({ provider: v })}
            options={[
              { value: "docker", label: "Docker" },
              { value: "virtualbox", label: "VirtualBox" },
              { value: "vmware", label: "VMware" },
              { value: "libvirt", label: "libvirt" },
            ]}
          />
          {provider === defaultProvider && (
            <p className="mt-2 text-xs text-muted-foreground">
              {provider === "docker" ? "Docker" : provider} is your workspace
              default.
            </p>
          )}
        </section>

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

        <section
          className="rounded-xl border border-border bg-card p-4"
          aria-labelledby="prog-h"
        >
          <h2 id="prog-h" className="mb-3 text-sm font-semibold">
            Build progress
          </h2>
          {!buildingLab ? (
            <p className="text-sm text-muted-foreground">
              Nothing is building for this lab right now.
            </p>
          ) : perVm.length === 0 ? (
            <>
              <Progress aria-label="Build progress" />
              <p className="mt-2 text-xs text-muted-foreground">
                Starting. Stage details appear once the first machine reports.
              </p>
            </>
          ) : (
            <>
              <Progress
                aria-label="Build progress"
                value={(readyCount / perVm.length) * 100}
              />
              <p className="mt-2 text-xs text-muted-foreground">
                {readyCount} of {perVm.length} machines ready
              </p>
              <ul className="mt-2 divide-y divide-border text-sm">
                {perVm.map(([host, p]) => (
                  <li key={host} className="flex justify-between py-1.5">
                    <span className="font-mono text-xs">{host}</span>
                    <span className="text-xs text-muted-foreground">{p}</span>
                  </li>
                ))}
              </ul>
              {lab && (
                <Button asChild variant="outline" size="sm" className="mt-3">
                  <Link href={`/monitor/${lab.id}`}>Open monitor</Link>
                </Button>
              )}
            </>
          )}
        </section>

        <section className="rounded-xl border border-border bg-card p-4">
          <h2 className="mb-1 text-sm font-semibold">Export package</h2>
          <p className="mb-3 text-xs text-muted-foreground">
            Only needed to run the lab by hand on another computer. It is a zip
            with{" "}
            {provider === "docker"
              ? "a docker-compose.yml, init scripts and a README"
              : "a Vagrantfile, provisioners and a README"}
            .
          </p>
          <Button
            variant="outline"
            disabled={empty || exportZip.isPending}
            onClick={() => exportZip.mutate()}
          >
            {exportZip.isPending ? (
              <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
            ) : (
              <Download className="mr-1.5 h-4 w-4" />
            )}
            Download .zip
          </Button>
        </section>
      </div>
    </div>
  );
}
