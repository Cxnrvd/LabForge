import type { Zone } from "@labforge/schema";

import { api } from "@/lib/api/client";
import { cidrsOverlap } from "@/lib/canvas/subnets";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";

/** The first other zone whose CIDR overlaps this one, if any. */
export function overlappingZone(cidr: string, others: Zone[]): Zone | null {
  return others.find((z) => z.cidr && cidrsOverlap(cidr, z.cidr)) ?? null;
}

/**
 * Add one router machine with a leg in every separate-network zone, and make it the router of each.
 * The first zone holds the router's own address; the rest become interfaces.
 */
export async function addRouterForZones(_selectedZoneId: string): Promise<void> {
  const store = useTopologyStore.getState();
  const plan = await api.subnetPlan(store.toTopology());
  const zones = store.nodes.filter(isZone).map((n) => n.data.zone).filter((z) => z.separate_network && z.cidr);
  if (zones.length === 0) return;
  const first = zones[0]!;
  const id = store.addNode(
    "router",
    { x: first.position.x + 24, y: first.position.y + 40 },
    { label: "Router" },
  );
  if (!id) return;
  const free = plan.free;
  useTopologyStore.getState().updateNodeConfig(id, (n) => ({
    ...n,
    config: {
      ...n.config,
      ip: free[first.id] ?? n.config.ip,
      interfaces: zones.slice(1).flatMap((z) => (free[z.id] ? [{ zone_id: z.id, ip: free[z.id]! }] : [])),
    },
  }));
  for (const z of zones) useTopologyStore.getState().updateZone(z.id, (zz) => ({ ...zz, router_id: id }));
}
