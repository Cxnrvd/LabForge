"use client";

import { protocolsLabel } from "@/lib/canvas/edge-protocols";
import * as React from "react";
import { BaseEdge, EdgeLabelRenderer, Position, getSmoothStepPath, type EdgeProps } from "@xyflow/react";
import { X } from "lucide-react";

import { useAttackHighlight } from "@/components/canvas/AttackPathOverlay";
import { useTopologyStore, type FlowEdgeData } from "@/lib/store/topology-store";
import { useUiStore } from "@/lib/store/ui-store";
import { cn } from "@/lib/utils/cn";

const CHIP_W = 84;
const CHIP_H = 22;

/** Chip centres already placed this frame, so two chips that land on each other can be nudged apart. */
const placed = new Map<string, { x: number; y: number }>();

/** Middle of the longest segment of the orthogonal route, where the chip goes. */
function chipAnchor(sx: number, sy: number, tx: number, ty: number, fallback: { x: number; y: number }): { x: number; y: number; axis: "x" | "y" } {
  const cx = (sx + tx) / 2;
  const h1 = Math.abs(cx - sx);
  const v = Math.abs(ty - sy);
  const h2 = Math.abs(tx - cx);
  if (tx <= sx) return { ...fallback, axis: "y" };
  if (v >= h1 && v >= h2) return { x: cx, y: (sy + ty) / 2, axis: "y" };
  if (h1 >= h2) return { x: (sx + cx) / 2, y: sy, axis: "x" };
  return { x: (cx + tx) / 2, y: ty, axis: "x" };
}

export function ProtocolEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  data,
  selected,
}: EdgeProps & { data?: FlowEdgeData }) {
  const [path, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition: Position.Right,
    targetPosition: Position.Left,
    borderRadius: 12,
    offset: 28,
  });
  const edge = data?.topologyEdge;
  const setSelectedEdge = useTopologyStore((s) => s.setSelectedEdge);
  const isSelected = useTopologyStore((s) => s.selectedEdgeId === id) || !!selected;
  const showChips = useUiStore((s) => s.protocolChips);
  const arrowheads = useUiStore((s) => s.arrowheads);
  const attack = useAttackHighlight();
  const [hovered, setHovered] = React.useState(false);

  const deny = edge?.rule === "deny";
  const onAttack = attack.active && attack.edges.has(id);
  const protocol = edge ? protocolsLabel(edge) : "TCP";
  const defaultLabel = protocol;
  const customLabel = edge?.label && edge.label !== defaultLabel ? edge.label : null;

  const anchor = chipAnchor(sourceX, sourceY, targetX, targetY, { x: labelX, y: labelY });
  let { x: cx, y: cy } = anchor;
  for (const [otherId, o] of placed) {
    if (otherId === id) continue;
    if (Math.abs(o.x - cx) < CHIP_W && Math.abs(o.y - cy) < CHIP_H) {
      if (anchor.axis === "x") cx += CHIP_W + 6;
      else cy += CHIP_H + 4;
    }
  }
  placed.set(id, { x: cx, y: cy });
  React.useEffect(() => () => void placed.delete(id), [id]);

  const stroke = deny || onAttack ? "hsl(var(--destructive))" : isSelected || hovered ? "hsl(var(--foreground))" : "hsl(var(--foreground) / 0.55)";
  const dashed = deny || !!edge?.dashed;
  const open = () => setSelectedEdge(id);

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        className={onAttack ? "lf-attack-edge" : undefined}
        style={{
          stroke,
          strokeWidth: isSelected || hovered ? 3 : 2,
          strokeDasharray: dashed ? "6 4" : undefined,
        }}
        markerEnd={arrowheads ? "url(#labforge-arrow)" : undefined}
        markerStart={arrowheads && edge?.bidirectional ? "url(#labforge-arrow)" : undefined}
      />
      {/* Wide invisible hit area so a thin line is easy to click. */}
      <path
        d={path}
        fill="none"
        stroke="transparent"
        strokeWidth={16}
        style={{ cursor: "pointer", pointerEvents: "stroke" }}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onClick={open}
      />
      {(showChips || isSelected || hovered) && (
        <EdgeLabelRenderer>
          <button
            type="button"
            onClick={open}
            onMouseEnter={() => setHovered(true)}
            onMouseLeave={() => setHovered(false)}
            style={{ position: "absolute", transform: `translate(-50%, -50%) translate(${cx}px, ${cy}px)`, pointerEvents: "all" }}
            className={cn(
              "nodrag nopan inline-flex h-[22px] items-center gap-1 whitespace-nowrap rounded-full border bg-background px-2 text-[10px] shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              deny ? "border-destructive/60 text-destructive" : isSelected ? "border-foreground" : "border-border",
            )}
            aria-label={`Edit connection ${protocol}${edge?.port ? ` ${edge.port}` : ""}`}
          >
            {deny && <X className="h-3 w-3" aria-hidden="true" />}
            {customLabel ? (
              <span className="font-semibold">{customLabel}</span>
            ) : (
              <>
                <span className="font-semibold">{protocol}</span>
                {edge?.port ? <span className="font-mono text-muted-foreground">{edge.port}</span> : null}
              </>
            )}
          </button>
        </EdgeLabelRenderer>
      )}
    </>
  );
}
