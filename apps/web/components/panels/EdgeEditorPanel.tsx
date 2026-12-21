"use client";

import * as React from "react";
import { useShallow } from "zustand/react/shallow";
import { Link2, Trash2, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SwitchRow } from "@/components/ui/switch";
import { InspectorShell } from "./InspectorShell";
import { isZone, useTopologyStore, type FlowNode } from "@/lib/store/topology-store";
import { edgeProtocols, protocolsLabel, toggleProtocol } from "@/lib/canvas/edge-protocols";
import { rulesKey, useCurrentTopology } from "@/lib/canvas/current-topology";
import { useFirewallRules } from "@/lib/api/hooks";
import type { Protocol, TopologyEdge } from "@labforge/schema";

const CHIPS: { value: Protocol; label: string; port: number | null }[] = [
  { value: "https", label: "HTTPS", port: 443 },
  { value: "http", label: "HTTP", port: 80 },
  { value: "ssh", label: "SSH", port: 22 },
  { value: "rdp", label: "RDP", port: 3389 },
  { value: "smb", label: "SMB", port: 445 },
  { value: "ldap", label: "LDAP", port: 389 },
  { value: "kerberos", label: "Kerberos", port: 88 },
  { value: "mysql", label: "MySQL", port: 3306 },
  { value: "modbus", label: "Modbus", port: 502 },
  { value: "syslog", label: "Syslog", port: 514 },
  { value: "dns", label: "DNS", port: 53 },
  { value: "tcp", label: "TCP", port: null },
  { value: "udp", label: "UDP", port: null },
  { value: "icmp", label: "ICMP", port: null },
  { value: "dnp3", label: "DNP3", port: 20000 },
  { value: "opcua", label: "OPC UA", port: 4840 },
  { value: "rtsp", label: "RTSP", port: 554 },
  { value: "mqtt", label: "MQTT", port: 1883 },
  { value: "custom", label: "Custom", port: null },
];

function parsePort(v: string): number | null {
  if (v.trim() === "") return null;
  const n = Number.parseInt(v, 10);
  return Number.isInteger(n) && n >= 1 && n <= 65535 ? n : null;
}

/** Human readable one line summary. Read only, and an annotation: nothing enforces it. */
export function ruleLine(edge: TopologyEdge, from: string, to: string): string {
  const verb = edge.rule === "deny" ? "Deny" : "Allow";
  const proto = protocolsLabel(edge);
  const dst = edge.port != null ? `:${edge.port}` : "";
  const src = edge.source_port != null ? ` from port ${edge.source_port}` : "";
  const dir = edge.bidirectional ? " (both ways)" : "";
  return `${verb} ${proto} ${from} to ${to}${dst}${src}${dir}`;
}

export function EdgeEditorPanel(): React.ReactElement | null {
  const edgeId = useTopologyStore((s) => s.selectedEdgeId);
  const edge = useTopologyStore((s) => s.edges.find((e) => e.id === s.selectedEdgeId)?.data?.topologyEdge);
  const names = useTopologyStore(
    useShallow((s) => {
      const out: Record<string, string> = {};
      for (const n of s.nodes) if (!isZone(n)) out[n.id] = (n as FlowNode).data.topologyNode.config.hostname;
      return out;
    }),
  );
  const updateEdge = useTopologyStore((s) => s.updateEdge);
  const removeEdge = useTopologyStore((s) => s.removeEdge);
  const setSelectedEdge = useTopologyStore((s) => s.setSelectedEdge);

  const [dst, setDst] = React.useState("");
  const [src, setSrc] = React.useState("");
  React.useEffect(() => {
    setDst(edge?.port != null ? String(edge.port) : "");
    setSrc(edge?.source_port != null ? String(edge.source_port) : "");
    // Reset the drafts only when another edge is selected.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [edgeId]);

  const topology = useCurrentTopology();
  const preview = useFirewallRules(topology, rulesKey(topology), !!edgeId);

  if (!edgeId || !edge) return null;
  const patch = (p: Partial<TopologyEdge>): void => updateEdge(edgeId, (e) => ({ ...e, ...p }));
  const protocolSet = new Set(edgeProtocols(edge));
  const from = names[edge.source] ?? edge.source;
  const to = names[edge.target] ?? edge.target;

  const labelOf = (p: Protocol): string => CHIPS.find((c) => c.value === p)?.label ?? p.toUpperCase();
  const setMain = (p: Protocol): void => {
    const mainPort = CHIPS.find((x) => x.value === p)?.port ?? null;
    const extras = (edge.extra_protocols ?? []).filter((x) => x !== p);
    patch({ protocol: p, extra_protocols: extras, port: mainPort ?? edge.port, label: null });
    if (mainPort != null) setDst(String(mainPort));
  };
  const addable = CHIPS.filter((c) => !protocolSet.has(c.value));

  return (
    <InspectorShell
      label="Connection inspector"
      icon={<Link2 className="size-5" aria-hidden="true" />}
      title={`${from} → ${to}`}
      subtitle="Edge"
      onClose={() => setSelectedEdge(null)}
      footer={
        <Button variant="outline" className="text-err hover:bg-err-t" onClick={() => removeEdge(edgeId)}>
          <Trash2 className="mr-2 size-4" aria-hidden="true" />
          Delete connection
        </Button>
      }
    >
      <div className="space-y-4">
        <div className="grid gap-1.5">
          <Label htmlFor="edge-protocol">Protocol</Label>
          <Select value={edge.protocol} onValueChange={(v) => setMain(v as Protocol)}>
            <SelectTrigger id="edge-protocol">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {CHIPS.map((c) => (
                <SelectItem key={c.value} value={c.value}>
                  {c.value === "tcp" || c.value === "udp" || c.value === "icmp" ? c.value : c.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="grid gap-1.5">
          <Label>Extra protocols</Label>
          <div className="flex flex-wrap items-center gap-1.5 rounded-md border border-line bg-bg-2 p-1.5">
            {(edge.extra_protocols ?? []).map((p) => (
              <Chip key={p} className="font-mono">
                {p}
                {CHIPS.find((c) => c.value === p)?.port ? `/${CHIPS.find((c) => c.value === p)?.port}` : ""}
                <button
                  type="button"
                  aria-label={`Remove ${labelOf(p)}`}
                  className="ml-1 text-ink-mute hover:text-ink"
                  onClick={() => patch(toggleProtocol(edge, p))}
                >
                  <X className="size-3" aria-hidden="true" />
                </button>
              </Chip>
            ))}
            <Select value="" onValueChange={(v) => patch(toggleProtocol(edge, v as Protocol))}>
              <SelectTrigger aria-label="Add a protocol" className="h-6 w-auto min-w-[8rem] border-0 bg-transparent px-1 text-xs text-ink-mute shadow-none">
                <SelectValue placeholder="Add a protocol" />
              </SelectTrigger>
              <SelectContent>
                {addable.map((c) => (
                  <SelectItem key={c.value} value={c.value}>
                    {c.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>

        <div className="grid gap-1.5">
          <Label htmlFor="edge-dst-port">Port</Label>
          <Input
            id="edge-dst-port"
            inputMode="numeric"
            placeholder="any"
            className="font-mono"
            value={dst}
            onChange={(e) => setDst(e.target.value)}
            onBlur={() => patch({ port: parsePort(dst) })}
          />
        </div>

        <div className="grid gap-1.5">
          <Label>Rule</Label>
          <Segmented
            aria-label="Firewall rule"
            value={edge.rule === "deny" ? "deny" : "allow"}
            onChange={(v) => patch({ rule: v })}
            options={[
              { value: "allow", label: "Allow" },
              { value: "deny", label: "Deny" },
            ]}
          />
        </div>

        <SwitchRow label="Both directions" checked={edge.bidirectional} onCheckedChange={(v) => patch({ bidirectional: v })} />

        <div className="grid gap-1.5">
          <code className="block rounded-md border border-line bg-bg-2 px-3 py-2 font-mono text-xs">{preview.data?.edges[edgeId] ?? "…"}</code>
          <p className="text-xs text-ink-mute">
            {topology.enforce_edges
              ? topology.provider === "docker"
                ? "Docker labs can't enforce edges yet, so this is a note."
                : "What the firewall will do on the target machine when enforcement is on."
              : "Edges aren't enforced in this lab, so this is a note. Turn on enforcement in the lab settings."}
          </p>
        </div>

        <details className="rounded-md border border-line px-3 py-2 text-xs">
          <summary className="cursor-pointer text-ink-dim">More options</summary>
          <div className="mt-3 grid gap-3">
            <div className="grid gap-1.5">
              <Label htmlFor="edge-src-port">Source port</Label>
              <Input
                id="edge-src-port"
                inputMode="numeric"
                placeholder="any"
                className="font-mono"
                value={src}
                onChange={(e) => setSrc(e.target.value)}
                onBlur={() => patch({ source_port: parsePort(src) })}
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="edge-label">Label</Label>
              <Input
                id="edge-label"
                maxLength={64}
                value={edge.label ?? ""}
                onChange={(e) => patch({ label: e.target.value === "" ? null : e.target.value })}
              />
            </div>
            <div className="grid gap-1.5">
              <Label>Line style</Label>
              <Segmented
                aria-label="Line style"
                value={edge.dashed ? "dashed" : "solid"}
                onChange={(v) => patch({ dashed: v === "dashed" })}
                options={[
                  { value: "solid", label: "Solid" },
                  { value: "dashed", label: "Dashed" },
                ]}
              />
            </div>
          </div>
        </details>
      </div>
    </InspectorShell>
  );
}
