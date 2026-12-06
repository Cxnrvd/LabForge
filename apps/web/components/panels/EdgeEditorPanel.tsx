"use client";

import * as React from "react";
import { useShallow } from "zustand/react/shallow";
import { ArrowLeftRight, ArrowRight, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { InspectorShell } from "./InspectorShell";
import { isZone, useTopologyStore, type FlowNode } from "@/lib/store/topology-store";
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
  const proto = edge.protocol.toUpperCase();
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

  if (!edgeId || !edge) return null;
  const patch = (p: Partial<TopologyEdge>): void => updateEdge(edgeId, (e) => ({ ...e, ...p }));
  const from = names[edge.source] ?? edge.source;
  const to = names[edge.target] ?? edge.target;

  return (
    <InspectorShell
      label="Connection inspector"
      icon={edge.bidirectional ? <ArrowLeftRight className="h-5 w-5" /> : <ArrowRight className="h-5 w-5" />}
      title="Connection"
      subtitle={`${from} to ${to}`}
      onClose={() => setSelectedEdge(null)}
      footer={
        <Button variant="outline" className="text-destructive hover:bg-destructive/10" onClick={() => removeEdge(edgeId)}>
          <Trash2 className="mr-2 h-4 w-4" />
          Delete connection
        </Button>
      }
    >
      <div className="space-y-5">
        <div className="grid gap-2">
          <Label>Protocol</Label>
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Protocol">
            {CHIPS.map((c) => (
              <Chip
                key={c.value}
                active={edge.protocol === c.value}
                onClick={() => {
                  patch({ protocol: c.value, port: c.port ?? edge.port, label: c.label });
                  if (c.port != null) setDst(String(c.port));
                }}
              >
                {c.label}
              </Chip>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div className="grid gap-2">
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
          <div className="grid gap-2">
            <Label htmlFor="edge-dst-port">Destination port</Label>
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
        </div>

        <div className="grid gap-2">
          <Label>Direction</Label>
          <Segmented
            aria-label="Direction"
            value={edge.bidirectional ? "both" : "one"}
            onChange={(v) => patch({ bidirectional: v === "both" })}
            options={[
              { value: "one", label: "One way" },
              { value: "both", label: "Both ways" },
            ]}
          />
        </div>

        <div className="grid gap-2">
          <Label>Firewall rule</Label>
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

        <div className="grid gap-2">
          <Label htmlFor="edge-label">Label</Label>
          <Input
            id="edge-label"
            maxLength={64}
            value={edge.label ?? ""}
            onChange={(e) => patch({ label: e.target.value === "" ? null : e.target.value })}
          />
        </div>

        <div className="grid gap-2">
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

        <div className="grid gap-2">
          <Label>Rule</Label>
          <code className="block rounded-md border border-border bg-muted/50 px-3 py-2 font-mono text-xs">{ruleLine(edge, from, to)}</code>
        </div>

        <Callout tone="info">
          The rule is saved with the topology as a note. It is not applied to the generated firewall or Compose network yet.
        </Callout>
      </div>
    </InspectorShell>
  );
}
