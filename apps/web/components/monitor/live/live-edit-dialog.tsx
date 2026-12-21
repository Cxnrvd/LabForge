"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, type ApiError, type LivePlan } from "@/lib/api/client";
import { useCurrentTopology } from "@/lib/canvas/current-topology";

/** What the lab on the canvas would change in this running lab. Nothing is applied from here. */
export function LiveEditDialog({ labId, open, onClose }: { labId: number; open: boolean; onClose: () => void }): React.ReactElement {
  const topology = useCurrentTopology();
  const q = useQuery<LivePlan, ApiError>({ queryKey: ["live-plan", labId, open], queryFn: () => api.liveEditPlan(labId, topology), enabled: open, retry: 0, staleTime: 0 });
  const p = q.data;
  const row = (kind: string, items: Array<{ hostname: string; action: string; fields?: string[] }>) =>
    items.map((i) => <li key={`${kind}${i.hostname}`}><span className="font-mono">{i.hostname}</span>: {i.action}{i.fields ? ` (${i.fields.join(", ")})` : ""}</li>);
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Changes on the canvas</DialogTitle>
          <DialogDescription>Compared with this running lab. Nothing changes until you rebuild.</DialogDescription>
        </DialogHeader>
        {q.isLoading && <p role="status">Comparing…</p>}
        {q.isError && <p role="alert">{q.error.detail}</p>}
        {p && (p.empty ? <p>The canvas matches this lab. There is nothing to apply.</p> : (
          <div className="space-y-3 text-sm">
            <ul className="list-disc pl-5">
              {row("a", p.added.map((x) => ({ ...x, action: "new machine, would be started" })))}
              {row("r", p.removed.map((x) => ({ ...x, action: "would be removed" })))}
              {row("c", p.changed.map((x) => ({ ...x, action: "would be rebuilt" })))}
              {p.edges.added.length + p.edges.removed.length + p.edges.changed.length > 0 && (
                <li>Connections: {p.edges.added.length} added, {p.edges.removed.length} removed, {p.edges.changed.length} changed{p.edges_need_firewall_update ? ". Firewall rules would need updating." : ". They are only drawn, so no machine is touched."}</li>
              )}
            </ul>
            {p.needs_rebuild && <p className="text-muted-foreground">Applying these to a running lab is not built yet. Stop the lab and launch it again to use them.</p>}
          </div>
        ))}
        <DialogFooter><Button variant="secondary" onClick={onClose}>Close</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
