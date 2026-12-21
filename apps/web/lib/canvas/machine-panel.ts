import type { TopologyNode } from "@labforge/schema";

import type { SubnetPlan } from "@/lib/api/client";

/** Who else has this address, as a hostname, or null. Interfaces count too. */
export function addressOwner(nodes: TopologyNode[], selfId: string, ip: string): string | null {
  const hit = nodes.find((n) => n.id !== selfId && (n.config.ip === ip || n.config.interfaces.some((i) => i.ip === ip)));
  return hit ? hit.config.hostname : null;
}

/** The next free address for a machine: from its separate zone, else from the lab network. */
export function freeFor(plan: SubnetPlan, nodeId: string): string | null {
  const zone = plan.zone_of[nodeId];
  return (zone ? plan.free[zone] : plan.lab_free) ?? null;
}

/** "Port 80 is used twice" for a validator message like "web01: packs a and b both use port 80". */
export function portClash(message: string): { port: string; packs: string[] } | null {
  const m = /packs ([\w.-]+) and ([\w.-]+) both use port (\d+)/.exec(message);
  return m ? { port: m[3]!, packs: [m[1]!, m[2]!] } : null;
}
