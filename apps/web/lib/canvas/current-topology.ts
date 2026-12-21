"use client";

import * as React from "react";
import type { LabConfig } from "@labforge/schema";

import { isZone, useTopologyStore } from "@/lib/store/topology-store";

/** The lab as it stands on the canvas, in the shape the API takes. */
export function useCurrentTopology(): LabConfig {
  const nodes = useTopologyStore((s) => s.nodes);
  const edges = useTopologyStore((s) => s.edges);
  const meta = useTopologyStore((s) => s.meta);
  return React.useMemo(
    () => ({
      id: meta.id,
      name: meta.name,
      description: meta.description,
      network_cidr: meta.network_cidr,
      enforce_edges: meta.enforce_edges ?? false,
      provider: meta.provider,
      version: "1.0",
      zones: [],
      dns: meta.dns ?? { zones: [], records: [], point_all_at_lab_dns: true },
      edges: edges.flatMap((e) => (e.data?.topologyEdge ? [e.data.topologyEdge] : [])),
      nodes: nodes.flatMap((n) => (!isZone(n) && "topologyNode" in n.data ? [n.data.topologyNode] : [])),
    }),
    [nodes, edges, meta],
  );
}

/** A stable key for what the rules depend on, so a drag doesn't re-ask the API. */
export function rulesKey(t: LabConfig): string {
  return JSON.stringify([
    t.enforce_edges,
    t.provider,
    t.network_cidr,
    t.nodes.map((n) => [n.id, n.type, n.config.hostname, n.config.ip, n.config.os]),
    t.edges.map((e) => [e.id, e.source, e.target, e.protocol, e.extra_protocols, e.port, e.rule, e.bidirectional]),
  ]);
}
