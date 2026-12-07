import type { Protocol, TopologyEdge } from "@labforge/schema";

type WithProtocols = Pick<TopologyEdge, "protocol"> & { extra_protocols?: Protocol[] | null };

/** Every protocol on a connection, the main one first. */
export function edgeProtocols(edge: WithProtocols): Protocol[] {
  const out: Protocol[] = [edge.protocol];
  for (const p of edge.extra_protocols ?? []) if (!out.includes(p)) out.push(p);
  return out;
}

/** "HTTPS + SSH": the default label for a connection. */
export function protocolsLabel(edge: WithProtocols): string {
  return edgeProtocols(edge)
    .map((p) => p.toUpperCase())
    .join(" + ");
}

/**
 * Click on a protocol chip: add it, or take it off. The main protocol is the first one chosen;
 * taking it off promotes the next one, and the last one cannot be removed.
 */
export function toggleProtocol(edge: WithProtocols, value: Protocol): { protocol: Protocol; extra_protocols: Protocol[] } {
  const all = edgeProtocols(edge);
  const next = all.includes(value) ? (all.length > 1 ? all.filter((p) => p !== value) : all) : [...all, value];
  return { protocol: next[0] ?? edge.protocol, extra_protocols: next.slice(1) };
}
