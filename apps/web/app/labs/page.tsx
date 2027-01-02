"use client";

/**
 * /labs: every lab as a table, with idle and expiry chips and a menu per row.
 *   GET /api/v1/labs, GET /api/v1/lab-insights, POST halt, POST resume, POST keep-running,
 *   POST export-bundle, POST import-bundle, GET evidence-options
 */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Clock,
  Download,
  FileText,
  FlaskConical,
  MoreHorizontal,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  UserRound,
} from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { EvidencePackDialog } from "@/components/labs/EvidencePackDialog";
import { ExportBundleDialog } from "@/components/labs/ExportBundleDialog";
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
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Input, InputWithIcon } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { StatusBadge } from "@/components/ui/status-badge";
import { DataTable, Td, Th } from "@/components/ui/table";
import { api, type ApiError, type LabInsight } from "@/lib/api/client";
import { expiryChip, idleChip } from "@/lib/lab-insights";
import { useLabActions } from "@/lib/lab-actions";
import { fetchLabs, labBucket, labGroup, labRowAction, timeAgo } from "@/lib/labs";
import { cn } from "@/lib/utils/cn";

interface Lab {
  id: number;
  name: string;
  topology_slug: string;
  provider: string;
  status: string;
  workspace_path?: string | null;
  updated_at: string;
}

type Filter = "all" | "running" | "paused" | "halted" | "failed";

const PROVIDER_LABELS: Record<string, string> = {
  virtualbox: "VirtualBox",
  vmware: "VMware",
  libvirt: "libvirt",
  docker: "Docker",
};

export default function LabsIndex(): React.ReactElement {
  const router = useRouter();
  const qc = useQueryClient();
  const labsQ = useQuery<Lab[]>({
    queryKey: ["labs"],
    queryFn: () => fetchLabs<Lab>(),
    refetchInterval: 5000,
  });
  const labs = React.useMemo(
    () => (Array.isArray(labsQ.data) ? labsQ.data : []),
    [labsQ.data],
  );
  const insightQ = useQuery({
    queryKey: ["lab-insights"],
    queryFn: () => api.labInsights(),
    refetchInterval: 15_000,
    retry: 0,
  });
  const insightById = React.useMemo(
    () => new Map((insightQ.data ?? []).map((i) => [i.id, i] as const)),
    [insightQ.data],
  );

  const [filter, setFilter] = React.useState<Filter>("all");
  const [search, setSearch] = React.useState("");
  const [exporting, setExporting] = React.useState<Lab | null>(null);
  const [evidence, setEvidence] = React.useState<Lab | null>(null);
  const [destroying, setDestroying] = React.useState<Lab | null>(null);

  const counts = React.useMemo(() => {
    const c = { all: labs.length, running: 0, paused: 0, halted: 0, failed: 0 };
    for (const l of labs) c[labGroup(l.status)] += 1;
    return c;
  }, [labs]);

  const rows = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    return labs.filter((l) => {
      if (filter !== "all" && labGroup(l.status) !== filter) return false;
      return (
        !q ||
        `${l.name} ${l.topology_slug} ${l.provider}`.toLowerCase().includes(q)
      );
    });
  }, [labs, filter, search]);

  const { start } = useLabActions();

  const keep = useMutation<LabInsight, ApiError, { lab: Lab; on: boolean }>({
    mutationFn: ({ lab, on }) => api.setKeepRunning(lab.id, on),
    onSuccess: (_d, { lab, on }) => {
      toast.success(on ? `${lab.name} will keep running` : `${lab.name} can pause when idle`);
      void qc.invalidateQueries({ queryKey: ["lab-insights"] });
    },
    onError: (e) => toast.error("Could not change that", { description: e.detail }),
  });

  const destroy = useMutation<unknown, ApiError, Lab>({
    mutationFn: (lab) => api.destroyLab(lab.id),
    onSuccess: (_d, lab) => {
      toast.success("Lab destroyed", { description: lab.name });
      setDestroying(null);
      void qc.invalidateQueries({ queryKey: ["labs"] });
      void qc.invalidateQueries({ queryKey: ["lab-insights"] });
    },
    onError: (e) => toast.error("Could not destroy the lab", { description: e.detail }),
  });

  // ---- import ----
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = React.useState(false);
  const [pendingFile, setPendingFile] = React.useState<File | null>(null);
  const [importPassword, setImportPassword] = React.useState("");
  const [importError, setImportError] = React.useState<string | null>(null);
  const importMut = useMutation<{ slug: string; name: string }, ApiError, { file: File; password?: string }>({
    mutationFn: ({ file, password }) => api.importBundle(file, password),
    onSuccess: (r) => {
      toast.success("Bundle imported", { description: `${r.name} is on the canvas.` });
      setPendingFile(null);
      setImportPassword("");
      router.push(`/build?topology=${encodeURIComponent(r.slug)}`);
    },
    onError: (e, vars) => {
      if (e.detail.toLowerCase().includes("password")) {
        setPendingFile(vars.file);
        setImportError(vars.password ? e.detail : null);
        return;
      }
      setPendingFile(null);
      toast.error("Could not import that file", { description: e.detail });
    },
  });
  const takeFile = (file: File | undefined): void => {
    if (!file) return;
    setImportPassword("");
    setImportError(null);
    importMut.mutate({ file });
  };

  const menuFor = (lab: Lab): React.ReactElement => {
    const ins = insightById.get(lab.id);
    const isRunning = labBucket(lab.status) === "running";
    return (
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="ghost"
            size="iconSm"
            aria-label={`Options for ${lab.name}`}
          >
            <MoreHorizontal aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-[220px]">
          <DropdownMenuItem asChild>
            <Link href={`/monitor/${lab.id}`}>
              <FlaskConical aria-hidden="true" />
              Open monitor
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem
            disabled={!isRunning}
            onSelect={() => keep.mutate({ lab, on: !ins?.keep_running })}
          >
            <Clock aria-hidden="true" />
            {ins?.keep_running ? "Allow idle pause" : "Keep running"}
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => setExporting(lab)}>
            <Download aria-hidden="true" />
            Export bundle…
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => setEvidence(lab)}>
            <Download aria-hidden="true" />
            Export evidence pack…
          </DropdownMenuItem>
          <DropdownMenuItem asChild>
            <Link href={`/labs/${lab.id}/sheet`}>
              <FileText aria-hidden="true" />
              Lab sheet (PDF)
            </Link>
          </DropdownMenuItem>
          <DropdownMenuItem disabled aria-describedby="handover-note">
            <UserRound aria-hidden="true" />
            Hand over…
            <span id="handover-note" className="ml-auto text-[11px] text-ink-mute">
              Needs accounts
            </span>
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem data-danger="" onSelect={() => setDestroying(lab)}>
            <Trash2 aria-hidden="true" />
            Destroy lab
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
    );
  };

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto flex max-w-[1180px] flex-col gap-4">
          <div className="flex flex-wrap items-start gap-3">
            <div className="min-w-0 grow">
              <h1 className="text-lg font-semibold">Labs</h1>
              <p className="text-xs text-ink-mute">Every lab you built, running or not.</p>
            </div>
            <input
              ref={fileRef}
              type="file"
              accept=".labforge"
              className="sr-only"
              tabIndex={-1}
              aria-label="Choose a .labforge bundle"
              onChange={(e) => {
                takeFile(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
            <Button variant="outline" onClick={() => fileRef.current?.click()}>
              <Upload aria-hidden="true" />
              Import bundle
            </Button>
            <Button asChild>
              <Link href="/build">
                <Plus aria-hidden="true" />
                New lab
              </Link>
            </Button>
          </div>

          {labsQ.isLoading ? (
            <p className="text-sm text-ink-mute">Loading labs</p>
          ) : !labsQ.data ? (
            <Callout tone="bad" title="Could not load your labs">
              LabForge&apos;s engine did not answer. This does not mean your labs are gone. Close LabForge and open it again.
            </Callout>
          ) : labs.length === 0 ? (
            <div className="rounded-lg border border-line bg-elev">
              <EmptyState
                Icon={FlaskConical}
                title="Nothing running here"
                description="Labs you start show up in this list."
                action={{ label: "Open canvas", href: "/build" }}
                secondaryAction={{ label: "Browse templates", href: "/templates" }}
              />
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2.5">
                <Segmented
                  aria-label="Lab status"
                  value={filter}
                  onChange={setFilter}
                  options={[
                    { value: "all", label: "All", count: counts.all },
                    { value: "running", label: "Running", count: counts.running },
                    { value: "paused", label: "Paused", count: counts.paused },
                    { value: "halted", label: "Stopped", count: counts.halted },
                    { value: "failed", label: "Failed", count: counts.failed },
                  ]}
                />
                <span className="flex-1" />
                <InputWithIcon
                  wrapperClassName="w-60"
                  placeholder="Search labs"
                  aria-label="Search labs"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                />
                <Button
                  variant="outline"
                  size="icon"
                  aria-label="Refresh"
                  onClick={() => {
                    void labsQ.refetch();
                    void insightQ.refetch();
                  }}
                  disabled={labsQ.isFetching}
                >
                  <RefreshCw aria-hidden="true" />
                </Button>
              </div>

              {rows.length === 0 ? (
                <div className="rounded-lg border border-line bg-elev">
                  <EmptyState
                    Icon={Search}
                    title="No labs match"
                    description="Try another filter or clear the search."
                  />
                </div>
              ) : (
                <DataTable twoLine aria-label="Labs">
                  <thead>
                    <tr>
                      <Th>Lab</Th>
                      <Th>Status</Th>
                      <Th>Provider</Th>
                      <Th>Machines</Th>
                      <Th>Network</Th>
                      <Th>
                        <span className="sr-only">Actions</span>
                      </Th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((lab) => {
                      const ins = insightById.get(lab.id);
                      const bucket = labBucket(lab.status);
                      const idle = idleChip(ins?.pauses_in_minutes ?? null);
                      const expiry = expiryChip(ins?.eval_expiry ?? null);
                      return (
                        <tr key={lab.id}>
                          <Td className="py-1.5">
                            <Link
                              href={`/labs/${lab.id}`}
                              className="font-semibold hover:underline"
                            >
                              {lab.name}
                            </Link>
                            <div className="mt-1 flex flex-wrap items-center gap-1.5 empty:hidden">
                              {idle && (
                                <Chip tone="warn">
                                  <Clock aria-hidden="true" />
                                  {idle}
                                </Chip>
                              )}
                              {expiry && <Chip tone={expiry.tone}>{expiry.text}</Chip>}
                              {bucket === "failed" && (
                                <span className="text-xs text-err">
                                  Build failed {timeAgo(lab.updated_at)}
                                </span>
                              )}
                            </div>
                          </Td>
                          <Td>
                            <StatusBadge state={lab.status} size="sm" />
                          </Td>
                          <Td>{PROVIDER_LABELS[lab.provider] ?? lab.provider}</Td>
                          <Td mono>
                            {ins?.machines != null
                              ? `${ins.machines} ${ins.machines === 1 ? "machine" : "machines"}`
                              : "None saved"}
                          </Td>
                          <Td mono>{ins?.network_cidr ?? "None saved"}</Td>
                          <Td actions>
                            <div className="flex items-center justify-end gap-1.5">
                              {bucket === "running" || bucket === "provisioning" ? (
                                <Button asChild size="sm" variant="outline">
                                  <Link href={`/monitor/${lab.id}`}>Open</Link>
                                </Button>
                              ) : (
                                <Button
                                  size="sm"
                                  variant="outline"
                                  disabled={start.isPending}
                                  onClick={() => start.mutate(lab)}
                                >
                                  {labRowAction(lab.status)}
                                </Button>
                              )}
                              {menuFor(lab)}
                            </div>
                          </Td>
                        </tr>
                      );
                    })}
                  </tbody>
                </DataTable>
              )}
            </>
          )}

          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              takeFile(e.dataTransfer.files[0]);
            }}
            className={cn(
              "flex items-center justify-center gap-2 rounded-lg border border-dashed border-line-2 p-4 text-center text-ink-mute transition-colors hover:border-ink-mute",
              dragging && "border-primary bg-bg-2",
            )}
          >
            <Upload className="size-4" aria-hidden="true" />
            <span className="text-xs">Import bundle: drop a .labforge file here</span>
          </button>
        </div>
      </div>

      <ExportBundleDialog
        lab={exporting}
        onOpenChange={(o) => {
          if (!o) setExporting(null);
        }}
      />
      <EvidencePackDialog
        lab={evidence}
        onOpenChange={(o) => {
          if (!o) setEvidence(null);
        }}
      />

      <Dialog
        open={destroying !== null}
        onOpenChange={(o) => {
          if (!o) setDestroying(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Destroy {destroying?.name}</DialogTitle>
            <DialogDescription>
              Its machines, network and data are removed. This cannot be undone. Export a bundle first if you want
              to keep the topology.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDestroying(null)}>
              Cancel
            </Button>
            <Button
              variant="dangerSolid"
              loading={destroy.isPending}
              onClick={() => destroying && destroy.mutate(destroying)}
            >
              Destroy lab
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={pendingFile !== null}
        onOpenChange={(o) => {
          if (!o) setPendingFile(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>This bundle is encrypted</DialogTitle>
            <DialogDescription>Enter the password it was exported with.</DialogDescription>
          </DialogHeader>
          <Field label="Password" htmlFor="import-password" error={importError}>
            <Input
              id="import-password"
              type="password"
              autoComplete="off"
              value={importPassword}
              aria-invalid={importError ? true : undefined}
              onChange={(e) => setImportPassword(e.target.value)}
            />
          </Field>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setPendingFile(null)}>
              Cancel
            </Button>
            <Button
              loading={importMut.isPending}
              disabled={importPassword.length === 0}
              onClick={() => pendingFile && importMut.mutate({ file: pendingFile, password: importPassword })}
            >
              Import
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
