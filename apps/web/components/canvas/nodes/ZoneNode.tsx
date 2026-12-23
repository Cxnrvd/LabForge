"use client";

import * as React from "react";
import { NodeResizer, type NodeProps } from "@xyflow/react";

import { Input } from "@/components/ui/input";
import { useLabLive } from "@/lib/canvas/use-lab-live";
import { useTopologyStore, type FlowZoneData } from "@/lib/store/topology-store";
import type { Zone, ZoneKind, ZoneShape } from "@labforge/schema";

/** Tint by kind. Zones without a kind keep the colour they were saved with. */
const KIND_TINT: Record<ZoneKind, string> = {
  external: "#ef4444",
  corporate: "#64748b",
  security: "#22c55e",
  subnet: "#94a3b8",
};

export function zoneTint(zone: Zone): string {
  return zone.kind ? KIND_TINT[zone.kind] : zone.color;
}

/** One closed path sized to the node, so the border never clips. */
export function zonePath(shape: ZoneShape, w: number, h: number): string {
  const rr = (r: number): string => {
    const k = Math.min(r, w / 2, h / 2);
    return `M${k},0H${w - k}A${k},${k} 0 0 1 ${w},${k}V${h - k}A${k},${k} 0 0 1 ${w - k},${h}H${k}A${k},${k} 0 0 1 0,${h - k}V${k}A${k},${k} 0 0 1 ${k},0Z`;
  };
  switch (shape) {
    case "rectangle":
      return rr(8);
    case "ellipse":
      return rr(Math.min(h / 2, 56));
    case "triangle": {
      // A trapezoid: wide enough at the top for a node near the top edge.
      const inset = Math.min(w * 0.18, 60);
      return `M${inset},2L${w - inset},2L${w - 2},${h - 2}L2,${h - 2}Z`;
    }
    case "cloud": {
      const r = Math.min(w, h) / 2.4;
      return rr(r);
    }
  }
}

/** Label offset grows for shapes whose corners curve away. */
function labelOffset(shape: ZoneShape, w: number, h: number): { left: number; top: number } {
  if (shape === "ellipse") return { left: Math.min(w * 0.1, 36) + 8, top: 10 };
  if (shape === "cloud") return { left: Math.min(w * 0.14, 48) + 8, top: Math.min(h * 0.08, 20) + 8 };
  if (shape === "triangle") return { left: Math.min(w * 0.18, 60) + 10, top: 10 };
  return { left: 12, top: 8 };
}

export function ZoneNode({ data, selected, width, height }: NodeProps) {
  const { zone } = data as FlowZoneData;
  const updateZone = useTopologyStore((s) => s.updateZone);
  const live = useLabLive();
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState(zone.label);
  React.useEffect(() => setDraft(zone.label), [zone.label]);

  const w = width ?? zone.size.width;
  const h = height ?? zone.size.height;
  const tint = zoneTint(zone);
  const d = React.useMemo(() => zonePath(zone.shape, w, h), [zone.shape, w, h]);
  const off = labelOffset(zone.shape, w, h);

  const commit = (): void => {
    setEditing(false);
    if (draft !== zone.label) updateZone(zone.id, (z) => ({ ...z, label: draft }));
  };

  return (
    // pointer-events-none on the outer wrapper lets clicks inside the zone's bounds fall
    // through to any topology node drawn on top (previously the zone's interior absorbed
    // the first click, so clicking a node inside the Perimeter selected the zone instead).
    // The SVG border, the label and the NodeResizer handles re-enable pointer events so
    // the zone itself stays selectable and resizable.
    <div className="relative h-full w-full pointer-events-none">
      <NodeResizer
        isVisible={selected ?? false}
        minWidth={120}
        minHeight={80}
        handleClassName="!h-2.5 !w-2.5 !rounded-sm !bg-background !border !border-foreground !pointer-events-auto"
        lineClassName="!border-foreground/60 !pointer-events-auto"
      />
      <svg className="absolute inset-0 h-full w-full overflow-visible" viewBox={`0 0 ${w} ${h}`} aria-hidden="true">
        <path
          d={d}
          fill={tint}
          fillOpacity={0.06}
          stroke={tint}
          strokeOpacity={selected ? 1 : 0.8}
          strokeWidth={selected ? 2 : 1}
          strokeDasharray="5 4"
          style={{ pointerEvents: "visibleStroke" }}
        />
      </svg>

      <div className="pointer-events-auto absolute z-10 flex items-center gap-1.5" style={{ left: off.left, top: off.top }}>
        {editing ? (
          <Input
            autoFocus
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={commit}
            onKeyDown={(e) => {
              if (e.key === "Enter") commit();
              if (e.key === "Escape") {
                setDraft(zone.label);
                setEditing(false);
              }
            }}
            className="nodrag h-6 w-40 bg-background px-2 text-xs font-semibold"
          />
        ) : (
          <button
            type="button"
            onClick={() => setEditing(true)}
            className="nodrag rounded px-0.5 text-xs font-semibold text-ink hover:bg-bg-2"
          >
            {zone.label || "Zone"}
          </button>
        )}
        {zone.cidr && (
          <span className="font-mono text-[11px] text-ink-mute">
            {zone.cidr}
          </span>
        )}
        {zone.separate_network && zone.cidr && <span className="rounded-full border border-line-2 px-1.5 text-[10px] text-ink-mute">subnet</span>}
        {live && (
          <span className="inline-flex items-center gap-1 rounded-full border border-[color-mix(in_srgb,var(--ok)_40%,transparent)] bg-background/90 px-1.5 py-0.5 text-[9px] font-semibold text-[var(--ok)]">
            <span className="h-1.5 w-1.5 rounded-full bg-[var(--ok)]" />
            LIVE
          </span>
        )}
      </div>
    </div>
  );
}
