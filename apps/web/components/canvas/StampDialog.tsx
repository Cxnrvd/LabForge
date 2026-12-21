"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { defaultPattern, MAX_STAMP, stampNames, type StampLayout } from "@/lib/stamp";
import { useTopologyStore, type FlowNode, type FlowZone } from "@/lib/store/topology-store";

/** Stamp copies of one machine: how many, what to call them, and how to lay them out. */
export function StampDialog({ nodeId, onClose }: { nodeId: string | null; onClose: () => void }): React.ReactElement {
  const nodes = useTopologyStore((s) => s.nodes);
  const stamp = useTopologyStore((s) => s.stampNode);
  const src = nodeId ? (nodes.find((n) => n.id === nodeId && n.type !== "zone") as FlowNode | undefined) : undefined;
  const base = src?.data.topologyNode.config.hostname ?? "";
  const [count, setCount] = React.useState("10");
  const [pattern, setPattern] = React.useState("");
  const [layout, setLayout] = React.useState<StampLayout>("grid");
  const [zoneId, setZoneId] = React.useState("");
  const zones = nodes.filter((n): n is FlowZone => n.type === "zone");
  React.useEffect(() => {
    if (nodeId) {
      setPattern(defaultPattern(base));
      setZoneId("");
    }
  }, [nodeId, base]);
  const taken = nodes.filter((n) => n.type !== "zone").map((n) => (n as FlowNode).data.topologyNode.config.hostname);
  const plan = stampNames(pattern, Number(count), taken);
  const shown = plan.names.slice(0, 3).join(", ") + (plan.names.length > 3 ? " …" : "");
  return (
    <Dialog open={!!nodeId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Stamp copies of {base}</DialogTitle>
          <DialogDescription>Each copy gets its own name and the next free address.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4">
          <div className="grid gap-1">
            <Label htmlFor="st-count">Count</Label>
            <Input id="st-count" className="w-24" inputMode="numeric" value={count} onChange={(e) => setCount(e.target.value)} />
            <span className="text-xs text-muted-foreground">1 to {MAX_STAMP}</span>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="st-pat">Name pattern</Label>
            <Input id="st-pat" className="font-mono" value={pattern} onChange={(e) => setPattern(e.target.value)} />
            <span role="status" className="text-xs text-muted-foreground">{plan.error ?? `Preview: ${shown}`}</span>
          </div>
          <fieldset className="grid gap-1">
            <legend className="text-sm font-medium">Layout</legend>
            <div className="flex gap-3 text-sm">
              {([["row", "Row"], ["grid", "Grid"], ["around", "Around the original"]] as const).map(([k, l]) => (
                <label key={k} className="flex items-center gap-1">
                  <input type="radio" name="st-layout" checked={layout === k} onChange={() => setLayout(k)} />
                  {l}
                </label>
              ))}
            </div>
          </fieldset>
          {zones.length > 0 && (
            <div className="grid gap-1">
              <Label htmlFor="st-zone">Zone</Label>
              <select id="st-zone" className="h-9 rounded-md border border-input bg-transparent px-2 text-sm" value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
                <option value="">Same place as the original</option>
                {zones.map((z) => (
                  <option key={z.id} value={z.id}>{z.data.zone.label || "Zone"}{z.data.zone.cidr ? ` (${z.data.zone.cidr})` : ""}</option>
                ))}
              </select>
              <span className="text-xs text-muted-foreground">Copies in a zone take addresses from its subnet.</span>
            </div>
          )}
        </div>
        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button
            disabled={!!plan.error}
            onClick={() => {
              if (nodeId) stamp(nodeId, plan.names, layout, zoneId || null);
              onClose();
            }}
          >
            Stamp {plan.names.length || ""} {plan.names.length === 1 ? "copy" : "copies"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
