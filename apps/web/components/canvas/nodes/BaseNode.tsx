"use client";

import * as React from "react";
import { Handle, Position, useConnection } from "@xyflow/react";
import { ShieldCheck, ShieldOff } from "lucide-react";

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
  running: "bg-[var(--ok)]",
  starting: "bg-[var(--warn)]",
  stopped: "bg-ink-mute",
};

const HANDLE =
  "!size-2.5 !rounded-full !border-2 !border-bg !bg-ink-dim transition-opacity duration-100";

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

  const enforced = useTopologyStore((s) => !!s.meta.enforce_edges && s.meta.provider !== "docker");
  const isAttacker = node.type === "attacker";
  const Shield = isAttacker ? ShieldOff : ShieldCheck;

  return (
    <div
      className="group relative flex w-[112px] flex-col items-center"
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
          "relative flex w-full cursor-pointer flex-col items-center gap-0.5 rounded-lg border px-1 py-1.5 transition-colors",
          selected ? "border-info bg-info-t" : "border-transparent group-hover:border-line-2",
          onAttackPath && "border-err bg-err-t",
          hasError && !selected && "border-err",
        )}
      >
        {enforced && (
          <span
            className={cn("absolute left-1.5 top-0.5", isAttacker ? "text-ink-faint" : "text-ink-mute")}
            title={isAttacker ? "Attacker machines stay open so callbacks land" : "Edges are enforced as firewall rules on this machine"}
          >
            <Shield className="size-3" aria-hidden="true" />
            <span className="sr-only">{isAttacker ? "Open to the lab" : "Firewall rules apply"}</span>
          </span>
        )}
        <span className="relative block size-[52px]">
          <IsoIcon name={symbol} className="size-[52px]" />
          <span
            className="absolute -left-0.5 bottom-0.5 inline-flex h-[18px] min-w-[18px] items-center justify-center rounded border border-line-2 bg-bg-1 p-px text-[8px] font-semibold uppercase text-ink-mute"
            title={osLabel}
          >
            {chip ? <OsChipIcon name={chip} size={14} /> : chipFallback(cfg.roles, osLabel)}
          </span>
        </span>

        {cfg.cves.length > 0 && (
          <NodeCvePopover nodeId={id} role={vendorRole ?? cfg.roles[0] ?? ""}>
            <span
              className="absolute -right-1.5 -top-1.5 inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-warn px-1 font-mono text-[10px] font-bold leading-none text-black"
              title={`${cfg.cves.length} pinned CVE${cfg.cves.length === 1 ? "" : "s"}`}
            >
              {cfg.cves.length}
            </span>
          </NodeCvePopover>
        )}

        {status && <span className={cn("absolute right-1 top-1 size-2 rounded-full", STATUS_DOT[status])} title={status} />}

        <b className="max-w-full truncate font-mono text-xs font-semibold">{cfg.hostname}</b>
        {cfg.ip && <span className="font-mono text-[11px] text-ink-mute">{cfg.ip}</span>}
      </div>
    </div>
  );
}
