"use client";

import * as React from "react";
import { AlertCircle } from "lucide-react";
import type { TopologyNode } from "@labforge/schema";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { notify } from "@/components/ui/toaster";
import { api } from "@/lib/api/client";
import { addressOwner, freeFor } from "@/lib/canvas/machine-panel";
import { isZone, useTopologyStore } from "@/lib/store/topology-store";

/** IP address with an Auto switch, a clash message with a one-click fix, and "Re-number all machines". */
export function IpField({
  node,
  update,
}: {
  node: TopologyNode;
  update: (fn: (c: TopologyNode["config"]) => TopologyNode["config"]) => void;
}): React.ReactElement {
  const nodes = useTopologyStore((s) => s.nodes);
  const topologyNodes = React.useMemo(() => nodes.filter((n) => !isZone(n)).map((n) => (n as { data: { topologyNode: TopologyNode } }).data.topologyNode), [nodes]);
  const owner = addressOwner(topologyNodes, node.id, node.config.ip);
  const [suggestion, setSuggestion] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const labCidr = useTopologyStore((s) => s.meta.network_cidr);
  const [autoFrom, setAutoFrom] = React.useState<string | null>(null);
  React.useEffect(() => {
    let live = true;
    if (!node.config.ip_auto) return;
    void api
      .subnetPlan(useTopologyStore.getState().toTopology())
      .then((p) => {
        const z = p.zone_of[node.id];
        if (live) setAutoFrom(z ? (p.zones.find((x) => x.zone_id === z)?.cidr ?? null) : null);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [node.config.ip_auto, node.id, node.config.ip]);

  React.useEffect(() => {
    let live = true;
    setSuggestion(null);
    if (!owner) return;
    void api
      .subnetPlan(useTopologyStore.getState().toTopology())
      .then((p) => live && setSuggestion(freeFor(p, node.id)))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [owner, node.id, node.config.ip]);

  const setAuto = async (on: boolean): Promise<void> => {
    if (!on) return update((c) => ({ ...c, ip_auto: false }));
    setBusy(true);
    try {
      const plan = await api.subnetPlan(useTopologyStore.getState().toTopology());
      const ip = freeFor(plan, node.id);
      update((c) => ({ ...c, ip_auto: true, ip: ip ?? c.ip }));
    } catch {
      notify.error("Could not pick an address", { description: "The API did not answer." });
    } finally {
      setBusy(false);
    }
  };

  const renumber = async (): Promise<void> => {
    setBusy(true);
    try {
      const { addresses } = await api.renumber(useTopologyStore.getState().toTopology());
      const store = useTopologyStore.getState();
      for (const [id, ip] of Object.entries(addresses)) store.updateNodeConfig(id, (n) => ({ ...n, config: { ...n.config, ip } }));
      notify.success(`Re-numbered ${Object.keys(addresses).length} machines`);
    } catch {
      notify.error("Could not re-number", { description: "The API did not answer." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-1.5">
      <Label htmlFor="ip">IP address</Label>
      <div className="flex items-center gap-3">
        <Input
          id="ip"
          value={node.config.ip}
          disabled={node.config.ip_auto}
          aria-invalid={!!owner}
          aria-describedby={owner ? "ip-clash" : undefined}
          onChange={(e) => update((c) => ({ ...c, ip: e.target.value }))}
          className={`font-mono ${owner ? "border-err" : ""}`}
        />
        <label className="flex shrink-0 items-center gap-2 text-xs text-ink-dim">
          <Switch checked={node.config.ip_auto} disabled={busy} onCheckedChange={(v) => void setAuto(v)} aria-label="Pick the address automatically" />
          Auto
        </label>
      </div>
      {node.config.ip_auto && <p className="text-[11px] text-ink-mute">Auto from {autoFrom ?? labCidr}</p>}
      {owner && (
        <p id="ip-clash" role="alert" className="flex flex-wrap items-center gap-2 text-xs text-err-fg">
          <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
          {node.config.ip} is used by {owner}.{suggestion ? ` Use ${suggestion}?` : ""}
          {suggestion && (
            <Button size="sm" variant="secondary" className="h-6 px-2" onClick={() => update((c) => ({ ...c, ip: suggestion }))}>
              Use
            </Button>
          )}
        </p>
      )}
      <button type="button" className="w-fit text-xs text-info-fg hover:underline" disabled={busy} onClick={() => void renumber()}>
        Re-number all machines
      </button>
    </div>
  );
}
