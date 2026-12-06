"use client";

import * as React from "react";
import { useReactFlow } from "@xyflow/react";
import { Factory, Layers, Monitor, Network, Search, Shapes, Shield } from "lucide-react";

import { IsoIcon } from "@/components/icons/IsoIcon";
import { Input } from "@/components/ui/input";
import { PALETTE_GROUPS, PALETTE_ITEMS, ZONE_TILES, type PaletteGroup, type PaletteItem } from "@/lib/canvas/palette-items";
import { useTopologyStore } from "@/lib/store/topology-store";
import { cn } from "@/lib/utils/cn";
import type { ZoneShape } from "@labforge/schema";

export const PALETTE_DROP_KEY = "application/x-labforge-palette";

export type PaletteDrop = { kind: "node"; item: PaletteItem } | { kind: "zone"; shape: ZoneShape };

/** Read what a drag from the palette carries, or null when the drag came from somewhere else. */
export function readPaletteDrop(event: DragEvent | React.DragEvent): PaletteDrop | null {
  const raw = event.dataTransfer?.getData(PALETTE_DROP_KEY) ?? "";
  if (!raw) return null;
  if (raw.startsWith("zone:")) return { kind: "zone", shape: raw.slice(5) as ZoneShape };
  const item = PALETTE_ITEMS.find((i) => i.id === raw);
  return item ? { kind: "node", item } : null;
}

type RailId = PaletteGroup | "all" | "zones";

const RAIL: { id: RailId; label: string; Icon: React.ComponentType<{ className?: string }> }[] = [
  { id: "all", label: "All", Icon: Layers },
  { id: "endpoints", label: "Endpoints", Icon: Monitor },
  { id: "network", label: "Network", Icon: Network },
  { id: "security", label: "Security", Icon: Shield },
  { id: "ics", label: "ICS and OT", Icon: Factory },
  { id: "zones", label: "Zones", Icon: Shapes },
];

/** Slim icon rail with a flyout. It closes on pick, on Esc, or when the same rail button is clicked again. */
export function FloatingPalette(): React.ReactElement {
  const { screenToFlowPosition } = useReactFlow();
  const addNode = useTopologyStore((s) => s.addNode);
  const addZone = useTopologyStore((s) => s.addZone);
  const [open, setOpen] = React.useState<RailId | null>(null);
  const [query, setQuery] = React.useState("");
  const rootRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") setOpen(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  const centre = (): { x: number; y: number } => {
    const el = rootRef.current?.closest(".react-flow") as HTMLElement | null;
    const r = el?.getBoundingClientRect();
    return screenToFlowPosition({ x: r ? r.left + r.width / 2 : window.innerWidth / 2, y: r ? r.top + r.height / 2 : window.innerHeight / 2 });
  };

  const pickNode = (item: PaletteItem): void => {
    const c = centre();
    addNode(item.type, { x: c.x - 52, y: c.y - 50 }, { label: item.nodeLabel, roles: item.roles });
    setOpen(null);
  };
  const pickZone = (shape: ZoneShape): void => {
    const c = centre();
    addZone(shape, { x: c.x - 160, y: c.y - 110 });
    setOpen(null);
  };

  const q = query.trim().toLowerCase();
  const items = PALETTE_ITEMS.filter(
    (i) =>
      (open === "all" || open === i.group) && (!q || i.label.toLowerCase().includes(q) || i.hint.toLowerCase().includes(q)),
  );
  const showAllSearch = open !== null && open !== "zones";

  return (
    <div ref={rootRef} className="absolute left-4 top-4 z-20 flex items-start gap-2">
      <nav aria-label="Add to canvas" className="flex flex-col gap-1 rounded-xl border border-border bg-background/95 p-1 shadow-lg backdrop-blur">
        {RAIL.map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            title={label}
            aria-label={label}
            aria-pressed={open === id}
            onClick={() => {
              setOpen((cur) => (cur === id ? null : id));
              setQuery("");
            }}
            className={cn(
              "inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
              open === id && "bg-foreground text-background hover:bg-foreground hover:text-background",
            )}
          >
            <Icon className="h-4 w-4" />
          </button>
        ))}
      </nav>

      {open && (
        <div role="dialog" aria-label={open === "zones" ? "Zones" : "Machines"} className="w-[248px] rounded-xl border border-border bg-background/95 p-2 shadow-lg backdrop-blur">
          {showAllSearch && (
            <div className="relative mb-2">
              <Search className="pointer-events-none absolute left-2 top-2 h-3.5 w-3.5 text-muted-foreground" />
              <Input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search machines"
                aria-label="Search machines"
                className="h-7 pl-7 text-xs"
              />
            </div>
          )}
          {open === "zones" ? (
            <div className="grid grid-cols-2 gap-1.5">
              {ZONE_TILES.map((z) => (
                <button
                  key={z.shape}
                  type="button"
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = "copy";
                    e.dataTransfer.setData(PALETTE_DROP_KEY, `zone:${z.shape}`);
                  }}
                  onClick={() => pickZone(z.shape)}
                  className="flex flex-col items-center gap-1 rounded-lg border border-border p-2 text-[11px] hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <svg viewBox="0 0 40 28" className="h-7 w-10" aria-hidden="true">
                    <ZoneGlyph shape={z.shape} />
                  </svg>
                  {z.label}
                </button>
              ))}
            </div>
          ) : items.length === 0 ? (
            <p className="px-1 py-3 text-xs text-muted-foreground">No machine matches &quot;{query}&quot;.</p>
          ) : (
            <div className="grid max-h-[60vh] grid-cols-2 gap-1.5 overflow-y-auto">
              {items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  draggable
                  title={item.hint}
                  onDragStart={(e) => {
                    e.dataTransfer.effectAllowed = "copy";
                    e.dataTransfer.setData(PALETTE_DROP_KEY, item.id);
                  }}
                  onClick={() => pickNode(item)}
                  className="flex flex-col items-center gap-0.5 rounded-lg border border-border p-1.5 text-[11px] hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <IsoIcon name={item.icon} className="h-10 w-10" />
                  <span className="max-w-full truncate">{item.label}</span>
                </button>
              ))}
            </div>
          )}
          {open !== null && PALETTE_GROUPS.length > 0 && <p className="mt-2 px-1 text-[10px] text-muted-foreground">Click to add, or drag onto the canvas.</p>}
        </div>
      )}
    </div>
  );
}

function ZoneGlyph({ shape }: { shape: ZoneShape }): React.ReactElement {
  const common = { fill: "currentColor", fillOpacity: 0.12, stroke: "currentColor", strokeWidth: 1.2 };
  if (shape === "rectangle") return <rect x="2" y="3" width="36" height="22" rx="3" {...common} />;
  if (shape === "ellipse") return <rect x="2" y="3" width="36" height="22" rx="11" {...common} />;
  if (shape === "triangle") return <path d="M10 3H30L38 25H2Z" {...common} />;
  return <rect x="2" y="3" width="36" height="22" rx="9" strokeDasharray="3 2" {...common} />;
}
