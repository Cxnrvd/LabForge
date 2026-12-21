"use client";

import * as React from "react";
import { useReactFlow, useViewport } from "@xyflow/react";
import { ArrowRight, Grid3x3, History, Hand, LayoutGrid, Maximize, MousePointer2, Redo2, Route, Shield, Undo2, ZoomIn, ZoomOut } from "lucide-react";

import { useCanvasActions } from "@/components/canvas/use-canvas-actions";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useTopologyStore } from "@/lib/store/topology-store";
import { useUiStore } from "@/lib/store/ui-store";
import { cn } from "@/lib/utils/cn";
import { HistoryDrawer } from "@/components/canvas/HistoryDrawer";

interface ToolProps {
  label: string;
  onClick: () => void;
  pressed?: boolean;
  disabled?: boolean;
  children: React.ReactNode;
}

function Tool({ label, onClick, pressed, disabled, children }: ToolProps): React.ReactElement {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          onClick={onClick}
          disabled={disabled}
          aria-label={label}
          aria-pressed={pressed}
          className={cn(
            "inline-flex h-7 min-w-7 items-center whitespace-nowrap justify-center gap-1.5 rounded-md px-2 text-xs text-ink-mute transition-colors hover:bg-bg-2 hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:pointer-events-none disabled:opacity-40",
            pressed && "border border-line-2 bg-bg-3 text-ink hover:bg-bg-3 hover:text-ink",
          )}
        >
          {children}
        </button>
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

const Sep = (): React.ReactElement => <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-line" />;

/** Top centre tools. The attack path button drops its text when the inspector is open to save room. */
export function FloatingToolbar({ inspectorOpen }: { inspectorOpen: boolean }): React.ReactElement {
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  const { zoom } = useViewport();
  const a = useCanvasActions();
  const ui = useUiStore();
  const undo = useTopologyStore((s) => s.undo);
  const redo = useTopologyStore((s) => s.redo);
  const canUndo = useTopologyStore((s) => s.past.length > 0);
  const canRedo = useTopologyStore((s) => s.future.length > 0);
  const [historyOpen, setHistoryOpen] = React.useState(false);

  return (
    <div role="toolbar" aria-label="Canvas tools" className={cn("absolute left-1/2 z-20 flex -translate-x-1/2 items-center gap-0.5 rounded-[10px] border border-line bg-bg-1 p-1", ui.rules ? "top-14" : "top-3")}>
      <Tool label="Select" pressed={ui.tool === "select"} onClick={() => ui.set({ tool: "select" })}>
        <MousePointer2 className="h-4 w-4" />
      </Tool>
      <Tool label="Pan" pressed={ui.tool === "pan"} onClick={() => ui.set({ tool: "pan" })}>
        <Hand className="h-4 w-4" />
      </Tool>
      <Tool label="Undo" onClick={undo} disabled={!canUndo}>
        <Undo2 className="h-4 w-4" />
      </Tool>
      <Tool label="Redo" onClick={redo} disabled={!canRedo}>
        <Redo2 className="h-4 w-4" />
      </Tool>
      <Sep />
      <Tool label="Fit to screen" onClick={() => void fitView({ padding: 0.2, duration: 300 })}>
        <Maximize className="h-4 w-4" />
      </Tool>
      <Tool label="Zoom out" onClick={() => void zoomOut({ duration: 150 })}>
        <ZoomOut className="h-4 w-4" />
      </Tool>
      <span className="min-w-9 text-center font-mono text-[11px] tabular-nums text-ink-mute" aria-live="off">
        {Math.round(zoom * 100)}%
      </span>
      <Tool label="Zoom in" onClick={() => void zoomIn({ duration: 150 })}>
        <ZoomIn className="h-4 w-4" />
      </Tool>
      <Sep />
      <Tool label="Arrange machines" onClick={a.autoLayout}>
        <LayoutGrid className="h-4 w-4" />
      </Tool>
      <Tool label="Arrowheads" pressed={ui.arrowheads} onClick={() => ui.set({ arrowheads: !ui.arrowheads })}>
        <ArrowRight className="h-4 w-4" />
      </Tool>
      <Tool label="Snap to grid" pressed={ui.snapToGrid} onClick={() => ui.set({ snapToGrid: !ui.snapToGrid })}>
        <Grid3x3 className="h-4 w-4" />
      </Tool>
      <Sep />
      <Tool label="Rules" pressed={ui.rules} onClick={() => ui.set({ rules: !ui.rules })}>
        <Shield className="h-4 w-4" />
        {!inspectorOpen && <span>Rules</span>}
      </Tool>
      <Tool label="Attack path" pressed={ui.attackPath} onClick={() => ui.set({ attackPath: !ui.attackPath })}>
        <Route className="h-4 w-4" />
        {!inspectorOpen && <span>Attack path</span>}
      </Tool>
      <Tool label="History" onClick={() => setHistoryOpen(true)}>
        <History className="h-4 w-4" />
      </Tool>
      <HistoryDrawer open={historyOpen} onClose={() => setHistoryOpen(false)} />
    </div>
  );
}
