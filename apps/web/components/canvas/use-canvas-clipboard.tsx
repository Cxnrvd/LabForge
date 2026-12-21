"use client";

import * as React from "react";

import { PasteDialog } from "@/components/canvas/PasteDialog";
import { notify } from "@/components/ui/toaster";
import { planPaste, type PastePlan, type Pasted } from "@/lib/canvas/paste";
import { freeIpFor, useTopologyStore, type FlowNode } from "@/lib/store/topology-store";
import type { TopologyEdge, TopologyNode } from "@labforge/schema";

interface Clip {
  nodes: TopologyNode[];
  edges: TopologyEdge[];
}

// Kept in memory for the page, so a copy survives switching tabs but not a reload.
let clip: Clip | null = null;

function inField(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}

function flowMachines(): FlowNode[] {
  return useTopologyStore.getState().nodes.filter((n): n is FlowNode => n.type !== "zone");
}

/** Cmd or Ctrl + C copies the selected machines, Cmd or Ctrl + V pastes them. Clashes open a dialog. */
export function CanvasClipboard(): React.ReactElement {
  const [plan, setPlan] = React.useState<PastePlan | null>(null);
  const labName = useTopologyStore((s) => s.meta.name);

  const copy = React.useCallback((): void => {
    const st = useTopologyStore.getState();
    const picked = flowMachines().filter((n) => n.selected || n.id === st.selectedNodeId);
    if (picked.length === 0) return;
    const ids = new Set(picked.map((n) => n.id));
    clip = {
      nodes: picked.map((n) => structuredClone(n.data.topologyNode)),
      edges: st.edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e) => structuredClone(e.data!.topologyEdge)),
    };
    notify.success(`Copied ${picked.length} ${picked.length === 1 ? "machine" : "machines"}`);
  }, []);

  const doPaste = React.useCallback((items: Pasted[]): void => {
    if (!clip) return;
    const made = useTopologyStore.getState().pasteMachines(clip, items);
    notify.success(`Pasted ${made.length} ${made.length === 1 ? "machine" : "machines"}`);
    setPlan(null);
  }, []);

  const paste = React.useCallback((): void => {
    if (!clip) return;
    const st = useTopologyStore.getState();
    const existing = flowMachines().map((n) => ({ hostname: n.data.topologyNode.config.hostname, ip: n.data.topologyNode.config.ip }));
    const next = planPaste(
      clip.nodes.map((n) => ({ id: n.id, hostname: n.config.hostname, ip: n.config.ip })),
      existing,
      (used) => freeIpFor(st.meta.network_cidr, used),
    );
    if (next.clashes.length === 0) doPaste(next.items);
    else setPlan(next);
  }, [doPaste]);

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey || inField(e)) return;
      if (window.getSelection()?.toString()) return;
      const k = e.key.toLowerCase();
      if (k === "c") copy();
      else if (k === "v" && clip) {
        e.preventDefault();
        paste();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [copy, paste]);

  const existing = plan ? flowMachines().map((n) => ({ hostname: n.data.topologyNode.config.hostname, ip: n.data.topologyNode.config.ip })) : [];
  return <PasteDialog plan={plan} labName={labName} existing={existing} onPaste={doPaste} onClose={() => setPlan(null)} />;
}
