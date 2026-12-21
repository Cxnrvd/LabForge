"use client";

import * as React from "react";
import { Square, Trash2 } from "lucide-react";

import { InspectorShell } from "@/components/panels/InspectorShell";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SwitchRow } from "@/components/ui/switch";
import { notify } from "@/components/ui/toaster";
import { addRouterForZones, overlappingZone } from "@/lib/canvas/subnet-actions";
import { isZone, useTopologyStore, type FlowNode } from "@/lib/store/topology-store";

const AUTO = "__auto__";
const NONE = "__none__";
const CIDR = /^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\/(?:3[0-2]|[12]?\d)$/;

/** Side panel for a selected zone: name, CIDR, and whether it is a real, separate network. */
export function ZoneInspector(): React.ReactElement | null {
  const selected = useTopologyStore((s) => s.nodes.find((n) => n.id === s.selectedNodeId));
  const zone = selected && isZone(selected) ? selected.data.zone : null;
  const nodes = useTopologyStore((s) => s.nodes);
  const updateZone = useTopologyStore((s) => s.updateZone);
  const removeZone = useTopologyStore((s) => s.removeZone);
  const setSelectedNode = useTopologyStore((s) => s.setSelectedNode);
  const [cidr, setCidr] = React.useState("");
  const [gateway, setGateway] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const zoneId = zone?.id;
  React.useEffect(() => {
    setCidr(zone?.cidr ?? "");
    setGateway(zone?.gateway ?? "");
    // Reset the drafts only when another zone is selected.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoneId]);
  if (!zone) return null;

  const machines = nodes.filter((n): n is FlowNode => !isZone(n)).map((n) => n.data.topologyNode);
  const routers = machines.filter((m) => m.type === "router" || m.type === "firewall");
  const others = nodes.filter(isZone).map((n) => n.data.zone).filter((z) => z.id !== zone.id && z.cidr);
  const overlap = cidr && CIDR.test(cidr) ? overlappingZone(cidr, others) : null;
  const invalid = cidr !== "" && !CIDR.test(cidr);
  const patch = (p: Partial<typeof zone>): void => updateZone(zone.id, (z) => ({ ...z, ...p }));
  const routerValue = zone.router_id ?? NONE;

  const setRouter = async (v: string): Promise<void> => {
    if (v === AUTO) {
      setBusy(true);
      try {
        await addRouterForZones(zone.id);
      } catch (e) {
        notify.error("Could not add a router", { description: e instanceof Error ? e.message : "The API did not answer." });
      } finally {
        setBusy(false);
      }
      return;
    }
    patch({ router_id: v === NONE ? null : v });
  };

  return (
    <InspectorShell
      label="Zone inspector"
      icon={<Square className="size-5" aria-hidden="true" />}
      title={zone.label || "Zone"}
      subtitle="Zone"
      onClose={() => setSelectedNode(null)}
      footer={
        <Button
          variant="outline"
          className="text-err hover:bg-err-t"
          onClick={() => {
            removeZone(zone.id);
            setSelectedNode(null);
          }}
        >
          <Trash2 className="mr-2 size-4" aria-hidden="true" />
          Delete zone
        </Button>
      }
    >
      <div className="space-y-4">
        <div className="grid gap-1.5">
          <Label htmlFor="zone-name">Name</Label>
          <Input id="zone-name" value={zone.label} maxLength={64} onChange={(e) => patch({ label: e.target.value })} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="zone-color">Colour</Label>
          <input
            id="zone-color"
            type="color"
            value={/^#[0-9a-fA-F]{6}$/.test(zone.color) ? zone.color : "#fbbf24"}
            onChange={(e) => patch({ color: e.target.value, kind: null })}
            className="h-8 w-16 cursor-pointer rounded border border-line bg-bg-2"
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="zone-cidr">CIDR</Label>
          <Input
            id="zone-cidr"
            className="font-mono"
            placeholder="10.10.2.0/24"
            value={cidr}
            aria-invalid={invalid || !!overlap}
            onChange={(e) => setCidr(e.target.value)}
            onBlur={() => {
              if (cidr === "") patch({ cidr: null });
              else if (CIDR.test(cidr)) patch({ cidr });
            }}
          />
          {invalid && <p className="text-xs text-err-fg">Use a range like 10.10.2.0/24.</p>}
          {overlap && <p className="text-xs text-err-fg">Overlaps {overlap.label || "another zone"} ({overlap.cidr}).</p>}
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="zone-gw">Gateway IP</Label>
          <Input
            id="zone-gw"
            className="font-mono"
            placeholder="from the router"
            value={gateway}
            onChange={(e) => setGateway(e.target.value)}
            onBlur={() => patch({ gateway: gateway === "" ? null : gateway })}
          />
        </div>
        <SwitchRow
          label="Make this a separate network"
          hint="Machines inside get addresses from the CIDR and reach other networks through a router."
          checked={zone.separate_network}
          disabled={!zone.cidr}
          onCheckedChange={(v) => patch({ separate_network: v })}
        />
        {zone.separate_network && (
          <div className="grid gap-1.5">
            <Label htmlFor="zone-router">Router</Label>
            <Select value={routerValue} onValueChange={(v) => void setRouter(v)} disabled={busy}>
              <SelectTrigger id="zone-router">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NONE}>No router yet</SelectItem>
                {routers.map((r) => (
                  <SelectItem key={r.id} value={r.id}>
                    {r.config.hostname}
                  </SelectItem>
                ))}
                <SelectItem value={AUTO}>Add a router automatically</SelectItem>
              </SelectContent>
            </Select>
          </div>
        )}
        {!zone.cidr && <Callout tone="info">Give the zone a CIDR to make it a separate network.</Callout>}
      </div>
    </InspectorShell>
  );
}

