"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";
import { slugify } from "@/lib/canvas/use-lab-live";
import { useTopologyStore } from "@/lib/store/topology-store";

/** Earlier saves of this lab. Pick one to see what is different from the lab as saved now, name it, or restore it. */
export function HistoryDrawer({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const slug = useTopologyStore((s) => slugify(s.meta.name));
  const loadTopology = useTopologyStore((s) => s.loadTopology);
  const qc = useQueryClient();
  const [picked, setPicked] = React.useState<number | null>(null);
  const [label, setLabel] = React.useState("");
  const list = useQuery({ queryKey: ["topology-versions", slug], queryFn: () => api.topologyVersions(slug), enabled: open, retry: 0 });
  const diff = useQuery({ queryKey: ["topology-version-diff", slug, picked], queryFn: () => api.topologyVersionDiff(slug, picked!), enabled: open && picked != null, retry: 0 });
  const rows = list.data?.versions ?? [];
  const current = rows.find((r) => r.id === picked);
  React.useEffect(() => setLabel(current?.label ?? ""), [current]);
  const name = useMutation<unknown, ApiError>({
    mutationFn: () => api.nameTopologyVersion(slug, picked!, label),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["topology-versions", slug] }); notify.success("Version named"); },
  });
  const restore = useMutation<unknown, ApiError>({
    mutationFn: async () => { loadTopology(await api.topologyVersion(slug, picked!)); },
    onSuccess: () => { notify.success("Version restored", { description: "Save the lab to keep it." }); onClose(); },
    onError: (e) => notify.error("Could not restore", { description: e.detail }),
  });
  const d = diff.data;
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-[560px]">
        <DialogHeader>
          <DialogTitle>History</DialogTitle>
          <DialogDescription>Each time you save, a version is kept (the last 50, plus any you name).</DialogDescription>
        </DialogHeader>
        {list.isError && <p role="alert">Could not load the history. Save the lab first.</p>}
        {list.data && rows.length === 0 && <p className="text-sm text-muted-foreground">No saved versions yet.</p>}
        <ul className="max-h-60 space-y-1 overflow-auto" aria-label="Versions">
          {rows.map((r) => (
            <li key={r.id}>
              <button type="button" aria-pressed={picked === r.id} onClick={() => setPicked(r.id)} className="w-full rounded-md border px-3 py-2 text-left text-sm aria-pressed:border-info aria-pressed:bg-info-t">
                <span className="font-mono text-xs text-muted-foreground">{new Date(r.created_at + "Z").toLocaleString()}</span>
                {r.label && <span className="ml-2 font-medium">★ {r.label}</span>}
                <span className="block">{r.summary}</span>
              </button>
            </li>
          ))}
        </ul>
        {current && (
          <div className="space-y-2 text-sm">
            <h3 className="font-medium">Compared with the lab as saved now</h3>
            {diff.isLoading ? <p role="status">Comparing…</p> : d && (d.empty ? <p>No difference.</p> : (
              <ul className="list-disc pl-5">
                {d.added.map((x) => <li key={x.id}><span className="font-mono">{x.hostname}</span> was added since</li>)}
                {d.removed.map((x) => <li key={x.id}><span className="font-mono">{x.hostname}</span> was removed since</li>)}
                {d.changed.map((x) => <li key={x.id}><span className="font-mono">{x.hostname}</span> changed: {x.fields.join(", ")}</li>)}
                {d.edges.added.length + d.edges.removed.length + d.edges.changed.length > 0 && <li>{d.edges.added.length + d.edges.removed.length + d.edges.changed.length} connection changes</li>}
              </ul>
            ))}
            <div className="flex items-end gap-2">
              <div className="grid flex-1 gap-1"><label htmlFor="ver-name" className="text-xs">Name this version</label><Input id="ver-name" value={label} maxLength={80} onChange={(e) => setLabel(e.target.value)} placeholder="Before the cut" /></div>
              <Button size="sm" variant="secondary" onClick={() => name.mutate()} disabled={name.isPending}>Save name</Button>
            </div>
          </div>
        )}
        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>Close</Button>
          <Button onClick={() => restore.mutate()} disabled={picked == null || restore.isPending}>Restore this version</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
