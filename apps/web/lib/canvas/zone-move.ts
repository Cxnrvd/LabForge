import { api } from "@/lib/api/client";
import { notify } from "@/components/ui/toaster";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";

const before = new Map<string, string | null>();

async function zonesNow(): Promise<{ zone_of: Record<string, string | null>; free: Record<string, string | null> } | null> {
  try {
    return await api.subnetPlan(useTopologyStore.getState().toTopology());
  } catch {
    return null;
  }
}

/** Remember which real zone a machine is in when a drag starts. */
export async function rememberZone(nodeId: string): Promise<void> {
  const plan = await zonesNow();
  if (plan) before.set(nodeId, plan.zone_of[nodeId] ?? null);
}

/**
 * When a drag ends inside a different separate-network zone, give the machine the next free address
 * from that zone and say so, with Undo. Routers keep their addresses: they have a leg in each zone.
 */
export async function settleMove(nodeId: string): Promise<void> {
  if (!before.has(nodeId)) return;
  const was = before.get(nodeId) ?? null;
  before.delete(nodeId);
  const plan = await zonesNow();
  const now = plan?.zone_of[nodeId] ?? null;
  if (!plan || !now || now === was) return;
  const store = useTopologyStore.getState();
  const node = store.nodes.find((n) => n.id === nodeId);
  const zone = store.nodes.find((n) => isZone(n) && n.id === now);
  if (!node || isZone(node) || !zone || !isZone(zone)) return;
  const cfg = node.data.topologyNode.config;
  if (zone.data.zone.router_id === nodeId || cfg.interfaces.some((i) => i.zone_id === now)) return;
  const ip = plan.free[now];
  if (!ip || ip === cfg.ip) return;
  store.updateNodeConfig(nodeId, (n) => ({ ...n, config: { ...n.config, ip } }));
  notify.info(`${cfg.hostname} moved to ${zone.data.zone.cidr}, new IP ${ip}`, {
    action: {
      label: "Undo",
      onClick: () => {
        // The address change and the move are two steps in the history.
        useTopologyStore.getState().undo();
        useTopologyStore.getState().undo();
      },
    },
  });
}
