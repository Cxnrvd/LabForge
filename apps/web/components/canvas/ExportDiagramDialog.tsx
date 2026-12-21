"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Switch } from "@/components/ui/switch";
import { notify } from "@/components/ui/toaster";
import { downloadString } from "@/lib/canvas/export";
import {
  DEFAULT_DIAGRAM,
  diagramDrawio,
  diagramFileName,
  diagramSvg,
  svgToPng,
  type DiagramFormat,
  type DiagramLabel,
  type DiagramOptions,
  type DiagramTheme,
  type Scene,
} from "@/lib/canvas/diagram-export";
import { useTopologyStore, type FlowNode, type FlowZone } from "@/lib/store/topology-store";

/** The lab as it is on the canvas right now. */
function sceneFromCanvas(): Scene {
  const { nodes, edges } = useTopologyStore.getState();
  const machines = nodes.filter((n): n is FlowNode => n.type !== "zone");
  const zones = nodes.filter((n): n is FlowZone => n.type === "zone");
  return {
    machines: machines.map((n) => ({
      id: n.id,
      x: n.position.x,
      y: n.position.y,
      hostname: n.data.topologyNode.config.hostname,
      ip: n.data.topologyNode.config.ip,
      roles: n.data.topologyNode.config.roles,
    })),
    links: edges.map((e) => ({ source: e.source, target: e.target, label: e.data?.topologyEdge?.protocol ?? undefined })),
    zones: zones.map((z) => ({ x: z.position.x, y: z.position.y, width: z.data.zone.size.width, height: z.data.zone.size.height, label: z.data.zone.label, color: z.data.zone.color })),
  };
}

const LABEL_OPTIONS: { id: DiagramLabel; label: string }[] = [
  { id: "hostname", label: "Hostname" },
  { id: "ip", label: "IP" },
  { id: "roles", label: "Roles" },
];

export function ExportDiagramDialog({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const labName = useTopologyStore((s) => s.meta.name);
  const [opts, setOpts] = React.useState<DiagramOptions>(DEFAULT_DIAGRAM);
  const [busy, setBusy] = React.useState(false);
  const scene = React.useMemo(() => (open ? sceneFromCanvas() : { machines: [], links: [], zones: [] }), [open]);
  const preview = React.useMemo(() => {
    // The draw.io file has no picture of its own, so its preview is the SVG.
    const svg = diagramSvg(scene, { ...opts, theme: opts.theme === "transparent" ? "light" : opts.theme });
    return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  }, [scene, opts]);
  const set = <K extends keyof DiagramOptions>(k: K, v: DiagramOptions[K]): void => setOpts((o) => ({ ...o, [k]: v }));
  const toggleLabel = (id: DiagramLabel): void => set("labels", opts.labels.includes(id) ? opts.labels.filter((l) => l !== id) : [...opts.labels, id]);

  const exportIt = async (): Promise<void> => {
    setBusy(true);
    try {
      const file = diagramFileName(labName, opts.format);
      if (opts.format === "svg") downloadString(diagramSvg(scene, opts), file, "image/svg+xml");
      else if (opts.format === "drawio") downloadString(diagramDrawio(scene, opts), file, "application/xml");
      else {
        const blob = await svgToPng(diagramSvg(scene, opts), opts.scale);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = file;
        a.click();
        URL.revokeObjectURL(url);
      }
      notify.success("Diagram exported", { description: file });
      onClose();
    } catch (e) {
      notify.error("Could not export the diagram", { description: e instanceof Error ? e.message : undefined });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Export diagram</DialogTitle>
          <DialogDescription>A picture of the lab as it is on the canvas.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 sm:grid-cols-[1fr_220px]">
          <div className="grid content-start gap-3">
            <div className="grid gap-1">
              <Label>Format</Label>
              <Segmented<DiagramFormat> aria-label="Format" value={opts.format} onChange={(v) => set("format", v)} options={[{ value: "png", label: "PNG" }, { value: "svg", label: "SVG" }, { value: "drawio", label: "draw.io" }]} />
            </div>
            <div className="grid gap-1">
              <Label>Theme</Label>
              <Segmented<DiagramTheme>
                aria-label="Theme"
                value={opts.theme}
                onChange={(v) => set("theme", v)}
                options={[{ value: "light", label: "Light" }, { value: "dark", label: "Dark" }, { value: "transparent", label: "Transparent", disabled: opts.format === "drawio" }]}
              />
            </div>
            <div className="grid gap-1">
              <Label>Scale</Label>
              <Segmented<"1" | "2"> aria-label="Scale" value={String(opts.scale) as "1" | "2"} onChange={(v) => set("scale", v === "2" ? 2 : 1)} options={[{ value: "1", label: "1×", disabled: opts.format !== "png" }, { value: "2", label: "2×", disabled: opts.format !== "png" }]} />
              {opts.format !== "png" && <span className="text-xs text-muted-foreground">Scale only applies to PNG.</span>}
            </div>
            <div className="flex items-center gap-2">
              <Switch id="dg-zones" checked={opts.zones} onCheckedChange={(v) => set("zones", v)} />
              <Label htmlFor="dg-zones">Include zones</Label>
            </div>
            <div className="grid gap-1">
              <Label>Labels</Label>
              <div className="flex flex-wrap gap-3" role="group" aria-label="Labels">
                {LABEL_OPTIONS.map((l) => (
                  <label key={l.id} className="flex items-center gap-1.5 text-sm">
                    <input type="checkbox" checked={opts.labels.includes(l.id)} onChange={() => toggleLabel(l.id)} />
                    {l.label}
                  </label>
                ))}
              </div>
            </div>
          </div>
          <div className="grid content-start gap-1">
            <Label>Preview</Label>
            <div className="flex h-40 items-center justify-center overflow-hidden rounded-md border border-line bg-bg-2">
              {scene.machines.length === 0 ? (
                <span className="px-3 text-center text-xs text-muted-foreground">Nothing on the canvas yet.</span>
              ) : (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={preview} alt="Preview of the exported diagram" className="max-h-full max-w-full" />
              )}
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={busy || scene.machines.length === 0} onClick={() => void exportIt()}>
            Export {opts.format === "drawio" ? "draw.io" : opts.format.toUpperCase()}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
