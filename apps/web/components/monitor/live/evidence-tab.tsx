"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Download, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type EvidenceItem } from "@/lib/api/client";

const KINDS = [
  { id: "triage", label: "Triage collection", note: "System info, processes, ports, logins, cron and recent auth logs, as one .tar.gz. Linux machines." },
  { id: "processes", label: "Process list", note: "Every running process, as JSON. Linux machines." },
] as const;

export function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function EvidenceTab({ labId, hosts, running }: { labId: number; hosts: string[]; running: boolean }): React.ReactElement {
  const qc = useQueryClient();
  const [host, setHost] = React.useState("");
  const [kind, setKind] = React.useState("");
  const [dialog, setDialog] = React.useState<{ kind: string; host: string | "all" } | null>(null);
  const q = useQuery({ queryKey: ["evidence", labId], queryFn: () => api.labEvidence(labId), retry: 0 });
  const items = (q.data?.items ?? []).filter((i) => (!host || i.host === host) && (!kind || i.kind === kind));

  const collect = useMutation<EvidenceItem[], ApiError, { kind: string; host: string | "all" }>({
    mutationFn: async ({ kind: k, host: h }) => {
      const targets = h === "all" ? hosts : [h];
      const out: EvidenceItem[] = [];
      for (const t of targets) out.push(await api.collectEvidence(labId, t, k));
      return out;
    },
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["evidence", labId] });
      notify.success(`Collected ${r.length} item${r.length === 1 ? "" : "s"}`);
      setDialog(null);
    },
    onError: (e) => {
      void qc.invalidateQueries({ queryKey: ["evidence", labId] });
      notify.error("Could not collect", { description: e.detail });
    },
  });
  const remove = useMutation<unknown, ApiError, string>({
    mutationFn: (id) => api.deleteEvidence(labId, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["evidence", labId] }),
    onError: (e) => notify.error("Could not delete", { description: e.detail }),
  });
  const copy = async (hash: string): Promise<void> => {
    try {
      await navigator.clipboard.writeText(hash);
      notify.success("sha256 copied");
    } catch {
      notify.error("Could not copy");
    }
  };
  const sel = "h-8 rounded-md border border-line bg-bg-1 px-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-info";

  return (
    <div className="grid gap-3 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Machine" className={sel} value={host} onChange={(e) => setHost(e.target.value)}>
          <option value="">All machines</option>
          {hosts.map((h) => (
            <option key={h}>{h}</option>
          ))}
        </select>
        <select aria-label="Type" className={sel} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">All types</option>
          <option value="capture">Packet capture</option>
          <option value="recording">Terminal recording</option>
          {KINDS.map((k) => (
            <option key={k.id} value={k.id}>
              {k.label}
            </option>
          ))}
        </select>
        <div className="grow" />
        <Button variant="secondary" disabled={!running || hosts.length === 0} onClick={() => setDialog({ kind: "triage", host: "all" })}>
          Collect from all machines…
        </Button>
      </div>
      {q.isError ? (
        <p role="alert" className="text-sm text-err-fg">{(q.error as unknown as ApiError).detail}</p>
      ) : q.isLoading ? (
        <p className="text-sm text-ink-dim">Loading evidence…</p>
      ) : items.length === 0 ? (
        <EmptyState
          title={q.data?.items.length ? "Nothing matches these filters" : "No evidence collected yet"}
          description={q.data?.items.length ? undefined : "Collect a triage package or process list from any machine to start a case."}
          action={q.data?.items.length ? undefined : running && hosts.length ? { label: "Collect from all machines…", onClick: () => setDialog({ kind: "triage", host: "all" }) } : undefined}
        />
      ) : (
        <div className="overflow-auto rounded-md border border-line">
          <table className="w-full text-left text-sm">
            <thead className="bg-bg-2 text-xs text-ink-mute">
              <tr>
                {["Machine", "Item", "Collected", "Size", "sha256", "Status", "Actions"].map((h) => (
                  <th key={h} className="px-3 py-2 font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id} className="border-t border-line">
                  <td className="px-3 py-2 font-mono">{i.host}</td>
                  <td className="px-3 py-2">{i.item}</td>
                  <td className="px-3 py-2 tabular-nums">{new Date(i.collected * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
                  <td className="px-3 py-2 tabular-nums">{sizeText(i.size)}</td>
                  <td className="px-3 py-2">
                    <button type="button" onClick={() => void copy(i.sha256)} aria-label={`Copy sha256 of ${i.item} from ${i.host}`} className="inline-flex cursor-pointer items-center gap-1 font-mono text-xs outline-none hover:text-ink focus-visible:ring-2 focus-visible:ring-info">
                      {i.sha256.slice(0, 6)}…{i.sha256.slice(-4)}
                      <Copy aria-hidden="true" className="size-3" />
                    </button>
                  </td>
                  <td className="px-3 py-2">Ready</td>
                  <td className="px-3 py-2">
                    <span className="flex gap-1">
                      {i.kind === "recording" && (
                        <Button asChild size="sm" variant="ghost">
                          <a href={`/monitor/${labId}/recordings/${i.id}`}>Play</a>
                        </Button>
                      )}
                      <Button asChild size="sm" variant="ghost">
                        <a href={api.evidenceFileUrl(labId, i.id)} download aria-label={`Download ${i.item} from ${i.host}`}>
                          <Download aria-hidden="true" className="size-3.5" /> Download
                        </a>
                      </Button>
                      <Button size="sm" variant="ghost" aria-label={`Delete ${i.item} from ${i.host}`} loading={remove.isPending && remove.variables === i.id} onClick={() => remove.mutate(i.id)}>
                        <Trash2 aria-hidden="true" className="size-3.5" />
                      </Button>
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="text-xs text-ink-mute">Memory dumps, disk images, recordings and sandbox reports are not built yet.</p>
      <CollectDialog state={dialog} hosts={hosts} busy={collect.isPending} onClose={() => setDialog(null)} onCollect={(k, h) => collect.mutate({ kind: k, host: h })} />
    </div>
  );
}

function CollectDialog({
  state,
  hosts,
  busy,
  onClose,
  onCollect,
}: {
  state: { kind: string; host: string | "all" } | null;
  hosts: string[];
  busy: boolean;
  onClose: () => void;
  onCollect: (kind: string, host: string | "all") => void;
}): React.ReactElement {
  const [kind, setKind] = React.useState("triage");
  React.useEffect(() => setKind(state?.kind ?? "triage"), [state]);
  const info = KINDS.find((k) => k.id === kind) ?? KINDS[0];
  const target = state?.host === "all" ? `${hosts.length} machine${hosts.length === 1 ? "" : "s"}` : state?.host;
  return (
    <Dialog open={!!state} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Collect from {target}</DialogTitle>
          <DialogDescription>{info.note}</DialogDescription>
        </DialogHeader>
        <div role="radiogroup" aria-label="What to collect" className="grid gap-1.5">
          {KINDS.map((k) => (
            <button
              key={k.id}
              type="button"
              role="radio"
              aria-checked={kind === k.id}
              onClick={() => setKind(k.id)}
              className={`rounded-md border px-3 py-2 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-info ${kind === k.id ? "border-info bg-info-t" : "border-line bg-bg-1 hover:bg-bg-2"}`}
            >
              {k.label}
            </button>
          ))}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={busy} loadingLabel="Collecting" onClick={() => state && onCollect(kind, state.host)}>
            Collect
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
