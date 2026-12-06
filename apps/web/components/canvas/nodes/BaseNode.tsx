"use client";

import * as React from "react";
import { Handle, Position, useConnection } from "@xyflow/react";

import { useAttackHighlight } from "@/components/canvas/AttackPathOverlay";
import { IsoIcon, OsChipIcon } from "@/components/icons/IsoIcon";
import { NodeCvePopover } from "@/components/canvas/NodeCvePopover";
import { lookupVendor } from "@/lib/icons/catalog";
import { useVendorCatalogVersion } from "@/lib/icons/use-vendor-catalog";
import { pickIsoSymbol, pickOsChip } from "@/lib/icons/iso";
import { useTopologyStore, type FlowNodeData } from "@/lib/store/topology-store";
import { cn } from "@/lib/utils/cn";
import { OS_LABELS, type NodeType } from "@labforge/schema";

interface BaseNodeProps {
  id: string;
  data: FlowNodeData;
  selected?: boolean;
  type: NodeType;
}

type RuntimeStatus = "running" | "starting" | "stopped";

const STATUS_DOT: Record<RuntimeStatus, string> = {
  running: "bg-[hsl(var(--ok))]",
  starting: "bg-[hsl(var(--warn))]",
  stopped: "bg-muted-foreground",
};

const HANDLE =
  "!h-2.5 !w-2.5 !rounded-full !border-2 !border-background !bg-foreground transition-opacity duration-100";

/** Two letters for the chip when there is no logo: from the first vendor role, else the OS name. */
function chipFallback(roles: readonly string[], osLabel: string): string {
  for (const role of roles) {
    const v = lookupVendor(role);
    if (v) return v.label.replace(/[^A-Za-z]/g, "").slice(0, 2);
  }
  return osLabel.replace(/[^A-Za-z]/g, "").slice(0, 2);
}

/**
 * One node on the canvas: a 64px isometric tile, a label pill, the IP under it, and small overlays.
 * Footprint is about 104 x 100 including the label (see NODE_W and NODE_H in the store).
 */
export function BaseNode({ id, data, selected }: BaseNodeProps) {
  useVendorCatalogVersion();
  const setSelectedNode = useTopologyStore((s) => s.setSelectedNode);
  const hasError = useTopologyStore((s) => s.validationIssues.some((i) => i.node_id === id && i.severity === "error"));
  const attack = useAttackHighlight();
  const connecting = useConnection().inProgress;

  const node = data.topologyNode;
  const cfg = node.config;
  const symbol = pickIsoSymbol(node.type, cfg.roles, node.label);
  const chip = pickOsChip(cfg.os, cfg.roles);
  const osLabel = OS_LABELS[cfg.os];
  const onAttackPath = attack.active && attack.nodes.has(id);
  const status = (data as { status?: RuntimeStatus }).status;
  const vendorRole = cfg.roles.find((r) => lookupVendor(r));
  const handlesShown = selected || connecting;

  return (
    <div
      className="group relative flex w-[104px] flex-col items-center"
      onClick={() => setSelectedNode(id)}
      role="button"
      tabIndex={0}
      aria-label={`${cfg.hostname}, ${node.label}`}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") setSelectedNode(id);
      }}
    >
      <Handle
        type="target"
        position={Position.Left}
        className={cn(HANDLE, handlesShown ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100")}
        style={{ top: 32 }}
      />
      <Handle
        type="source"
        position={Position.Right}
        className={cn(HANDLE, handlesShown ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100")}
        style={{ top: 32 }}
      />

      <div
        className={cn(
          "relative h-16 w-16 cursor-pointer rounded-xl border bg-card transition-shadow",
          selected ? "border-foreground ring-2 ring-foreground/70" : "border-border group-hover:border-foreground/40",
          onAttackPath && "border-destructive/60 bg-destructive/10",
          hasError && "border-destructive ring-1 ring-destructive/60",
        )}
      >
        <IsoIcon name={symbol} className="h-full w-full" />

        {cfg.cves.length > 0 && (
          <NodeCvePopover nodeId={id} role={vendorRole ?? cfg.roles[0] ?? ""}>
            <span
              className="absolute -left-1.5 -top-1.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold leading-none text-destructive-foreground ring-2 ring-background"
              title={`${cfg.cves.length} pinned CVE${cfg.cves.length === 1 ? "" : "s"}`}
            >
              {cfg.cves.length}
            </span>
          </NodeCvePopover>
        )}

        <span
          className="absolute -bottom-1.5 -left-1.5 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full border border-border bg-background px-0.5 text-[8px] font-semibold uppercase text-muted-foreground"
          title={osLabel}
        >
          {chip ? <OsChipIcon name={chip} size={14} /> : chipFallback(cfg.roles, osLabel)}
        </span>

        {status && (
          <span
            className={cn("absolute -bottom-1 -right-1 h-3 w-3 rounded-full ring-2 ring-background", STATUS_DOT[status])}
            title={status}
          />
        )}
      </div>

      <div
        className={cn(
          "mt-1.5 max-w-[104px] truncate rounded-full border px-2 py-0.5 text-[11px] font-medium leading-tight",
          selected ? "border-foreground bg-foreground text-background" : "border-border bg-background text-foreground",
        )}
      >
        {cfg.hostname}
      </div>
      {cfg.ip && <div className="mt-0.5 font-mono text-[10px] leading-tight text-muted-foreground">{cfg.ip}</div>}
    </div>
  );
}
