"use client";

/**
 * /labs/[id]: lab detail with Overview, Nodes, Topology, Activity and Settings tabs.
 *   GET /labs/{id}, /labs/{id}/topology, /labs/{id}/heartbeat, /labs/{id}/endpoints, /labs/{id}/log
 *   POST /labs/{id}/halt, POST /labs/build, DELETE /labs/{id}
 */

import * as React from "react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ReactFlowProvider } from "@xyflow/react";
import {
  Activity,
  ArrowLeft,
  Check,
  Copy,
  Eye,
  EyeOff,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { IsoIcon } from "@/components/icons/IsoIcon";
import { NodeControls } from "@/components/labs/NodeControls";
import { LiveCanvas } from "@/components/monitor/LiveCanvas";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { EvidencePackDialog } from "@/components/labs/EvidencePackDialog";
import { StatusBadge } from "@/components/ui/status-badge";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tile } from "@/components/ui/tile";
import { api, type ApiError, type LabEndpoint } from "@/lib/api/client";
import { pickIsoSymbol } from "@/lib/icons/iso";
import { useLabActions } from "@/lib/lab-actions";
import { labBucket, timeAgo } from "@/lib/labs";
import { expiryMachines } from "@/lib/lab-insights";
import { effectiveNodeState } from "@/lib/node-actions";
import { OS_LABELS, type LabConfig, type TopologyNode } from "@labforge/schema";

interface Lab {
  id: number;
  name: string;
  topology_slug: string;
  provider: string;
  status: string;
  workspace_path?: string | null;
  updated_at: string;
}

const TABS = ["overview", "nodes", "topology", "activity", "settings"] as const;
type TabId = (typeof TABS)[number];

function CopyButton({
  text,
  label,
}: {
  text: string;
  label: string;
}): React.ReactElement {
  const [done, setDone] = React.useState(false);
  return (
    <Button
      variant="ghost"
      size="icon"
      className="h-7 w-7"
      aria-label={label}
      onClick={() => {
        void navigator.clipboard.writeText(text).then(() => {
          setDone(true);
          window.setTimeout(() => setDone(false), 1500);
        });
      }}
    >
      {done ? (
        <Check className="h-3.5 w-3.5" />
      ) : (
        <Copy className="h-3.5 w-3.5" />
      )}
    </Button>
  );
}

function Password({ value }: { value: string }): React.ReactElement {
  const [show, setShow] = React.useState(false);
  return (
    <span className="inline-flex items-center gap-1 font-mono text-xs">
      {show ? value : "•".repeat(Math.min(10, Math.max(4, value.length)))}
      <Button
        variant="ghost"
        size="icon"
        className="h-6 w-6"
        aria-label={show ? "Hide password" : "Show password"}
        onClick={() => setShow((v) => !v)}
      >
        {show ? (
          <EyeOff className="h-3.5 w-3.5" />
        ) : (
          <Eye className="h-3.5 w-3.5" />
        )}
      </Button>
    </span>
  );
}

export default function LabDetailPage(): React.ReactElement {
  return (
    <React.Suspense
      fallback={
        <div className="p-6 text-sm text-muted-foreground">Loading lab</div>
      }
    >
      <Inner />
    </React.Suspense>
  );
}

function Inner(): React.ReactElement {
  const params = useParams<{ id: string }>();
  const search = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const id = Number(params?.id);
  const enabled = Number.isFinite(id);
  const tabParam = search?.get("tab");
  const tab: TabId = (TABS as readonly string[]).includes(tabParam ?? "")
    ? (tabParam as TabId)
    : "overview";

  const labQ = useQuery<Lab>({
    queryKey: ["lab", id],
    queryFn: () => fetch(`/api/v1/labs/${id}`).then((r) => r.json()),
    enabled,
    refetchInterval: 8000,
  });
  const topoQ = useQuery<LabConfig>({
    queryKey: ["lab-topology", id],
    queryFn: () => api.getLabTopology(id),
    enabled,
    retry: 0,
  });
  const hbQ = useQuery({
    queryKey: ["lab-heartbeat", id],
    queryFn: () => api.getLabHeartbeat(id),
    enabled,
    refetchInterval: 6000,
    retry: 0,
  });
  const insightQ = useQuery({
    queryKey: ["lab-insights"],
    queryFn: () => api.labInsights(),
    enabled,
    refetchInterval: 30_000,
    retry: 0,
  });
  const insight = insightQ.data?.find((i) => i.id === id);
  const [evidenceOpen, setEvidenceOpen] = React.useState(false);
  const [rebuildOpen, setRebuildOpen] = React.useState(false);
  const epQ = useQuery<LabEndpoint[]>({
    queryKey: ["lab-endpoints", id],
    queryFn: () => api.labEndpoints(id),
    enabled,
    retry: 0,
  });
  const logQ = useQuery({
    queryKey: ["lab-log", id],
    queryFn: () => api.getLabLog(id, 120),
    enabled: enabled && tab === "activity",
    refetchInterval: 5000,
    retry: 0,
  });

  const lab = labQ.data;
  const topo = topoQ.data;
  const nodes: TopologyNode[] = React.useMemo(() => topo?.nodes ?? [], [topo]);
  const vms = React.useMemo(() => hbQ.data?.vms ?? [], [hbQ.data]);
  const stateOf = (hostname: string): string =>
    effectiveNodeState(
      vms.find((v) => v.hostname === hostname)?.state ??
        // No heartbeat entry for this machine: a stopped or paused lab says it for them.
        (lab?.status === "stopped" || lab?.status === "paused" ? lab.status : "unknown"),
      lab?.status,
    );
  const endpoints = React.useMemo(
    () => (Array.isArray(epQ.data) ? epQ.data : []),
    [epQ.data],
  );
  const bucket = labBucket(lab?.status ?? "");

  const setTab = (t: string): void => router.replace(`/labs/${id}?tab=${t}`);

  const { stop, start, pause } = useLabActions();
  const [confirmDelete, setConfirmDelete] = React.useState(false);
  const destroy = useMutation<unknown, ApiError>({
    mutationFn: () => api.destroyLab(id),
    onSuccess: () => {
      toast.success("Lab deleted");
      void qc.invalidateQueries({ queryKey: ["labs"] });
      router.push("/labs");
    },
    onError: (e) =>
      toast.error("Could not delete the lab", { description: e.detail }),
  });

  const rebuild = useMutation<unknown, ApiError>({
    mutationFn: async () => api.buildLab(await api.getLabTopology(id), { replace: true }),
    onSuccess: () => {
      toast.success("Rebuilding the lab", { description: "Follow it on the Monitor page." });
      setRebuildOpen(false);
      void qc.invalidateQueries({ queryKey: ["labs"] });
      void qc.invalidateQueries({ queryKey: ["lab-insights"] });
      router.push(`/monitor/${id}`);
    },
    onError: (e) => toast.error("Could not rebuild the lab", { description: e.detail }),
  });

  if (!enabled) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6 text-sm text-destructive">Invalid lab id.</div>
      </>
    );
  }
  if (labQ.isLoading) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6 text-sm text-muted-foreground">Loading lab</div>
      </>
    );
  }
  if (!lab || (lab as { detail?: unknown }).detail) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6">
          <EmptyState
            title="Lab not found"
            description="It may have been deleted."
            action={{ label: "Back to labs", href: "/labs" }}
          />
        </div>
      </>
    );
  }

  const ramMb = nodes.reduce((a, n) => a + n.config.memory_mb, 0);
  const pinnedCves = nodes.reduce((a, n) => a + n.config.cves.length, 0);
  const running = vms.filter((v) => v.state === "running").length;
  const loginFor = (n: TopologyNode): string =>
    `${n.config.credentials.username}`;

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <Link
          href="/labs"
          className="mb-3 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Labs
        </Link>
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <h1 className="text-lg font-semibold">{lab.name}</h1>
          <StatusBadge state={lab.status} />
          <Chip>{lab.provider}</Chip>
          {topo && <Chip mono>{topo.network_cidr}</Chip>}
          <p className="basis-full text-sm text-muted-foreground">
            {`${lab.provider}, ${nodes.length} ${nodes.length === 1 ? "machine" : "machines"}${topo ? `, ${topo.network_cidr}` : ""}. Last change ${timeAgo(lab.updated_at) || "unknown"}.`}
            {insight?.template && (
              <>
                {" "}
                From template {insight.template.name} v{insight.template.version}
                {insight.template.update_available && ` · v${insight.template.latest_version} available`}
              </>
            )}
          </p>
          <div className="ml-auto flex flex-wrap gap-2">
            {bucket === "running" && (
              <Button
                variant="outline"
                disabled={stop.isPending}
                onClick={() => stop.mutate(lab)}
              >
                Stop
              </Button>
            )}
            {bucket === "running" && lab.provider !== "docker" && (
              <Button
                variant="outline"
                disabled={pause.isPending}
                onClick={() => pause.mutate(lab)}
              >
                Pause
              </Button>
            )}
            {bucket === "failed" && (
              <Button
                disabled={start.isPending}
                onClick={() => start.mutate(lab)}
              >
                Retry start
              </Button>
            )}
            {bucket === "halted" && (
              <Button
                disabled={start.isPending}
                onClick={() => start.mutate(lab)}
              >
                Launch
              </Button>
            )}
            <Button asChild variant="outline">
              <Link href={`/monitor/${id}`}>
                <Activity className="mr-1.5 h-4 w-4" />
                Monitor
              </Link>
            </Button>
            <Button variant="outline" onClick={() => setEvidenceOpen(true)}>
              Export evidence pack…
            </Button>
            <Button asChild variant="outline">
              <Link
                href={`/build?topology=${encodeURIComponent(lab.topology_slug)}`}
              >
                Open in canvas
              </Link>
            </Button>
          </div>
        </div>

        {insight?.template?.update_available && (
          <Callout
            tone="info"
            title="Template update available"
            className="mb-3"
            action={
              <Button asChild size="sm" variant="outline">
                <Link href={`/labs/${id}/template-diff`}>See what changed</Link>
              </Button>
            }
          >
            From template {insight.template.name} v{insight.template.version}. Version{" "}
            {insight.template.latest_version} is available.
          </Callout>
        )}
        {insight?.eval_expiry?.show && (
          <Callout
            tone={insight.eval_expiry.expired ? "bad" : "warn"}
            title={
              insight.eval_expiry.expired
                ? "Windows evaluation has expired"
                : `Windows evaluation expires in ${insight.eval_expiry.days_left} ${insight.eval_expiry.days_left === 1 ? "day" : "days"}`
            }
            className="mb-3"
            action={
              <Button size="sm" variant="outline" onClick={() => setRebuildOpen(true)}>
                Rebuild with a fresh image
              </Button>
            }
          >
            {expiryMachines(insight.eval_expiry)} {insight.eval_expiry.machines.length === 1 ? "uses" : "use"} a Windows
            evaluation image. After that {insight.eval_expiry.machines.length === 1 ? "it stops" : "they stop"} starting.
          </Callout>
        )}
        <EvidencePackDialog
          lab={evidenceOpen ? { id, name: lab.name } : null}
          onOpenChange={setEvidenceOpen}
        />
        <Dialog open={rebuildOpen} onOpenChange={setRebuildOpen}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Rebuild {lab.name} with a fresh image</DialogTitle>
              <DialogDescription>
                The current machines and their data are destroyed first, then the lab is built again from its
                topology. Export anything you want to keep before you start.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button variant="ghost" onClick={() => setRebuildOpen(false)}>
                Cancel
              </Button>
              <Button disabled={rebuild.isPending} onClick={() => rebuild.mutate()}>
                Rebuild lab
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>

        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="mb-5">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="nodes">
              Machines{nodes.length > 0 ? ` (${nodes.length})` : ""}
            </TabsTrigger>
            <TabsTrigger value="topology">Topology</TabsTrigger>
            <TabsTrigger value="activity">Activity</TabsTrigger>
            <TabsTrigger value="settings">Settings</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="space-y-5">
            <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(180px,1fr))]">
              <Tile
                label="Status"
                value={<StatusBadge state={lab.status} />}
                hint={`last change ${timeAgo(lab.updated_at) || "unknown"}`}
              />
              <Tile
                label="Machines"
                value={
                  vms.length > 0 ? `${running} / ${nodes.length}` : nodes.length
                }
                hint={
                  vms.length > 0 && running < nodes.length
                    ? `${nodes.length - running} not running`
                    : undefined
                }
              />
              <Tile
                label="Memory"
                value={`${(ramMb / 1024).toFixed(1)} GB`}
                hint="allocated to machines"
              />
              <Tile
                label="Pinned CVEs"
                value={pinnedCves}
                hint="across all machines"
              />
            </div>

            <section className="rounded-xl border border-border bg-card p-4">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="text-sm font-semibold">Machines</h2>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setTab("nodes")}
                >
                  View all
                </Button>
              </div>
              {nodes.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  This lab has no machines.
                </p>
              ) : (
                <ul className="flex flex-wrap gap-4">
                  {nodes.map((n) => (
                    <li
                      key={n.id}
                      className="flex w-24 flex-col items-center text-center"
                    >
                      <IsoIcon
                        name={pickIsoSymbol(
                          n.type,
                          n.config.roles,
                          n.label ?? n.config.hostname,
                        )}
                        size={56}
                      />
                      <span className="mt-1 w-full truncate text-xs font-medium">
                        {n.config.hostname}
                      </span>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {n.config.ip}
                      </span>
                      {vms.length > 0 && (
                        <StatusBadge
                          state={stateOf(n.config.hostname)}
                          size="sm"
                        />
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="rounded-xl border border-border bg-card p-4">
              <h2 className="mb-1 text-sm font-semibold">Reach this lab</h2>
              <p className="mb-3 text-xs text-muted-foreground">
                Addresses on this computer, and the login each machine uses.
              </p>
              {endpoints.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {bucket === "running"
                    ? "No published ports for this lab."
                    : "Start the lab to get addresses."}
                </p>
              ) : (
                <ul className="divide-y divide-border">
                  {endpoints.map((e) => {
                    const node = nodes.find(
                      (n) => n.config.hostname === e.host,
                    );
                    const target = e.url ?? e.address;
                    return (
                      <li
                        key={`${e.host}-${e.host_port}`}
                        className="flex flex-wrap items-center gap-3 py-2 text-sm"
                      >
                        <span className="w-32 truncate font-medium">
                          {e.host}
                        </span>
                        <Chip>{e.label}</Chip>
                        <code className="font-mono text-xs">{target}</code>
                        <CopyButton
                          text={target}
                          label={`Copy address for ${e.host}`}
                        />
                        {node && (
                          <span className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
                            login{" "}
                            <span className="font-mono text-foreground">
                              {loginFor(node)}
                            </span>
                            <Password
                              value={node.config.credentials.password}
                            />
                          </span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
          </TabsContent>

          <TabsContent value="nodes">
            {nodes.length === 0 ? (
              <EmptyState
                title="No machines"
                description="This lab has no machines yet."
              />
            ) : (
              <DataTable>
                <thead>
                  <tr>
                    <Th>Machine</Th>
                    <Th>Image</Th>
                    <Th>IP</Th>
                    <Th>Login</Th>
                    <Th>Ports</Th>
                    <Th>Status</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody>
                  {nodes.map((n) => {
                    const ports = endpoints
                      .filter((e) => e.host === n.config.hostname)
                      .map((e) => e.host_port);
                    return (
                      <tr key={n.id}>
                        <Td>
                          <div className="flex items-center gap-2">
                            <IsoIcon
                              name={pickIsoSymbol(
                                n.type,
                                n.config.roles,
                                n.label ?? n.config.hostname,
                              )}
                              size={28}
                            />
                            <div>
                              <div className="font-medium">
                                {n.config.hostname}
                              </div>
                              <div className="text-xs text-muted-foreground">
                                {n.type.replace(/_/g, " ")}
                              </div>
                            </div>
                          </div>
                        </Td>
                        <Td className="text-xs">
                          {n.config.compose_image ?? OS_LABELS[n.config.os]}
                        </Td>
                        <Td className="font-mono text-xs">{n.config.ip}</Td>
                        <Td className="font-mono text-xs">{loginFor(n)}</Td>
                        <Td className="font-mono text-xs">
                          {ports.length ? ports.join(", ") : "none"}
                        </Td>
                        <Td>
                          <StatusBadge
                            state={stateOf(n.config.hostname)}
                            size="sm"
                          />
                        </Td>
                        <Td>
                          <div className="flex items-center gap-1.5">
                            <NodeControls
                              labId={id}
                              hostname={n.config.hostname}
                              state={stateOf(n.config.hostname)}
                            />
                            <Button asChild variant="ghost" size="sm">
                              <Link href={`/monitor/${id}`}>Monitor</Link>
                            </Button>
                          </div>
                        </Td>
                      </tr>
                    );
                  })}
                </tbody>
              </DataTable>
            )}
          </TabsContent>

          <TabsContent value="topology">
            {topo ? (
              <div className="h-[520px] overflow-hidden rounded-xl border border-border">
                <ReactFlowProvider>
                  <LiveCanvas
                    topology={topo}
                    vms={vms}
                    flows={hbQ.data?.flows ?? []}
                  />
                </ReactFlowProvider>
              </div>
            ) : (
              <EmptyState
                title="No topology"
                description="The topology for this lab could not be loaded."
              />
            )}
          </TabsContent>

          <TabsContent value="activity">
            {logQ.isLoading ? (
              <p className="text-sm text-muted-foreground">Loading activity</p>
            ) : !logQ.data || logQ.data.length === 0 ? (
              <EmptyState
                title="No activity yet"
                description="Provisioning and runtime output appears here."
              />
            ) : (
              <ol className="space-y-1 rounded-xl border border-border bg-card p-4 font-mono text-xs">
                {logQ.data.map((line, i) => (
                  <li
                    key={i}
                    className="whitespace-pre-wrap break-words text-muted-foreground"
                  >
                    {line}
                  </li>
                ))}
              </ol>
            )}
          </TabsContent>

          <TabsContent value="settings" className="max-w-xl space-y-5">
            <section className="rounded-xl border border-border bg-card p-4">
              <h2 className="mb-3 text-sm font-semibold">Details</h2>
              <dl className="grid grid-cols-[120px_1fr] gap-y-2 text-sm">
                <dt className="text-muted-foreground">Name</dt>
                <dd>{lab.name}</dd>
                <dt className="text-muted-foreground">Provider</dt>
                <dd>{lab.provider}</dd>
                <dt className="text-muted-foreground">Topology</dt>
                <dd className="font-mono text-xs">{lab.topology_slug}</dd>
                <dt className="text-muted-foreground">Folder</dt>
                <dd className="break-all font-mono text-xs">
                  {lab.workspace_path ?? "not set"}
                </dd>
              </dl>
              <p className="mt-3 text-xs text-muted-foreground">
                To rename a lab or change its provider, edit the topology on the
                canvas and build it again.
              </p>
            </section>
            <Callout tone="bad" title="Delete this lab">
              <p>
                Stops the lab, removes its containers or VMs and deletes its
                data. This cannot be undone.
              </p>
              <Button
                variant="outline"
                className="mt-3 text-destructive hover:bg-destructive/10"
                onClick={() => setConfirmDelete(true)}
              >
                <Trash2 className="mr-2 h-4 w-4" />
                Delete lab
              </Button>
            </Callout>
          </TabsContent>
        </Tabs>
      </div>

      <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete {lab.name}?</DialogTitle>
            <DialogDescription>
              The lab, its containers or VMs and its data will be destroyed.
              This cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setConfirmDelete(false)}>
              Cancel
            </Button>
            <Button
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
              disabled={destroy.isPending}
              onClick={() => destroy.mutate()}
            >
              Delete lab
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
