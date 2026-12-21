"use client";

import * as React from "react";
import { Route } from "lucide-react";

import { useUiStore } from "@/lib/store/ui-store";
import { cn } from "@/lib/utils/cn";
import { computeAttackPaths, pathColour } from "@/lib/canvas/attack-paths";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";
import type { LabConfig } from "@labforge/schema";

/**
 * Compact panel anchored bottom-right that runs the attack-path
 * heuristic against the current topology and shows the top 3 paths
 * sorted by risk. Toggling the panel on writes the involved-edge set
 * into a session var the canvas reads to highlight those edges.
 */
const HIGHLIGHT_EVENT = "labforge:attack-path-highlight";

export function dispatchAttackHighlight(detail: {
  edges: string[];
  nodes: string[];
  active: boolean;
}): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(new CustomEvent(HIGHLIGHT_EVENT, { detail }));
}

export function useAttackHighlight() {
  const [state, setState] = React.useState<{
    edges: Set<string>;
    nodes: Set<string>;
    active: boolean;
  }>({ edges: new Set(), nodes: new Set(), active: false });

  React.useEffect(() => {
    const handler = (ev: Event) => {
      const detail = (ev as CustomEvent).detail as {
        edges: string[];
        nodes: string[];
        active: boolean;
      };
      setState({
        edges: new Set(detail.edges),
        nodes: new Set(detail.nodes),
        active: detail.active,
      });
    };
    window.addEventListener(HIGHLIGHT_EVENT, handler);
    return () => window.removeEventListener(HIGHLIGHT_EVENT, handler);
  }, []);
  return state;
}

export function AttackPathOverlay() {
  const nodes = useTopologyStore((s) => s.nodes);
  const edges = useTopologyStore((s) => s.edges);
  const meta = useTopologyStore((s) => s.meta);
  const visible = useUiStore((s) => s.attackPath);

  const topology: LabConfig = React.useMemo(() => {
    return {
      id: meta.id,
      name: meta.name,
      description: meta.description,
      network_cidr: meta.network_cidr,
      enforce_edges: meta.enforce_edges ?? false,
      provider: meta.provider,
      version: "1.0",
      zones: [],
      dns: meta.dns ?? { zones: [], records: [], point_all_at_lab_dns: true },
      edges: edges.map((e) => e.data!.topologyEdge),
      nodes: nodes
        .filter((n) => !isZone(n))
        .map((n) => ("data" in n && "topologyNode" in n.data ? n.data.topologyNode : null))
        .filter((n): n is NonNullable<typeof n> => n !== null),
    };
  }, [nodes, edges, meta]);

  const result = React.useMemo(() => computeAttackPaths(topology), [topology]);

  React.useEffect(() => {
    if (!visible) {
      dispatchAttackHighlight({ edges: [], nodes: [], active: false });
      return;
    }
    dispatchAttackHighlight({
      edges: Array.from(result.involvedEdges),
      nodes: Array.from(result.involvedNodes),
      active: true,
    });
  }, [visible, result.involvedEdges, result.involvedNodes]);

  // Nothing to show if no attackers / no edges.
  if (!visible) return null;

  const top = result.paths.slice(0, 1);
  const topology0 = topology;
  const hostOf = (id: string): string => topology0.nodes.find((n) => n.id === id)?.config.hostname ?? id;
  return (
    <div className="absolute bottom-14 left-4 z-20 w-80 rounded-xl border border-border bg-background/95 p-3 text-xs shadow-lg backdrop-blur" role="status">
      <div className="mb-1.5 flex items-center gap-2">
        <Route className="h-3.5 w-3.5 text-destructive" aria-hidden="true" />
        <span className="font-semibold">Attack path</span>
        {top[0] && (
          <span className="ml-auto rounded-full px-2 py-0.5 text-[10px] font-semibold" style={{ color: pathColour(top[0].score), border: `1px solid ${pathColour(top[0].score)}` }}>
            SCORE {top[0].score}
          </span>
        )}
      </div>
      {top.length === 0 ? (
        <p className="text-muted-foreground">
          {topology.nodes.some((n) => n.type === "attacker")
            ? "No path from an attacker to a high-value asset. Pin CVEs or add vulnerable roles to your targets."
            : "Add an attacker node to see a path."}
        </p>
      ) : (
        <>
          <p className="font-mono text-[11px] leading-snug">{top[0]!.nodes.map(hostOf).join(" → ")}</p>
          {top[0]!.rationale.length > 0 && <p className="mt-1 text-[10px] text-muted-foreground">{top[0]!.rationale.join(" · ")}</p>}
        </>
      )}
      <p className="mt-1.5 text-[10px] text-muted-foreground">Heuristic, not an exploit planner.</p>
    </div>
  );
}
