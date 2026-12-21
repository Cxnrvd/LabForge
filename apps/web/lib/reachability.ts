import type { LabConfig } from "@labforge/schema";

export type Cell = { kind: "self" | "allowed" | "denied" | "blocked" | "open"; text: string; edge?: string };

/** What each machine may reach, from the lab's edges and its rules. */
export function reachability(topology: LabConfig): { hosts: { id: string; name: string }[]; cell: (from: string, to: string) => Cell } {
  const hosts = topology.nodes.map((n) => ({ id: n.id, name: n.config.hostname }));
  const nameOf = new Map(hosts.map((h) => [h.id, h.name]));
  const enforced = topology.enforce_edges ?? false;
  const cell = (from: string, to: string): Cell => {
    if (from === to) return { kind: "self", text: "–" };
    const found = topology.edges.filter((e) => (e.source === from && e.target === to) || (e.bidirectional && e.source === to && e.target === from));
    if (found.length === 0) return enforced ? { kind: "blocked", text: "blocked" } : { kind: "open", text: "open" };
    const denied = found.find((e) => e.rule === "deny");
    const e = denied ?? found[0]!;
    const what = e.port ? `${e.protocol ?? "tcp"}/${e.port}` : (e.protocol ?? "any");
    const edge = `${nameOf.get(e.source)} → ${nameOf.get(e.target)}${e.bidirectional ? " (both ways)" : ""}`;
    return denied ? { kind: "denied", text: `denied ${what}`, edge } : { kind: "allowed", text: `${what} allowed`, edge };
  };
  return { hosts, cell };
}
