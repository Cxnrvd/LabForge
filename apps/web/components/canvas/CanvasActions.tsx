"use client";

import * as React from "react";

import {
  openCommandPalette,
  useComboLabel,
  useShortcut,
} from "@/lib/shortcuts";
import {
  BookOpen,
  CheckCircle2,
  Download,
  FileJson,
  FilePlus2,
  FileStack,
  Hammer,
  Loader2,
  MoreHorizontal,
  Play,
  Save,
  Upload,
  Command as CommandIcon,
} from "lucide-react";

import { useCanvasActions } from "@/components/canvas/use-canvas-actions";
import { CanvasClipboard } from "@/components/canvas/use-canvas-clipboard";
import { ExportDiagramDialog } from "@/components/canvas/ExportDiagramDialog";
import { ImportDialog } from "@/components/canvas/ImportDialog";
import { ScenarioStoryDialog } from "@/components/canvas/ScenarioStoryDialog";
import { StartFromTemplateDialog } from "@/components/canvas/StartFromTemplateDialog";
import { TopologyMetaPopover } from "@/components/canvas/TopologyMetaPopover";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Kbd } from "@/components/ui/kbd";
import { useTopologyStore } from "@/lib/store/topology-store";

/** Top bar of the canvas page: lab name, Validate, More, Save, Generate lab. */
export function CanvasActions(): React.ReactElement {
  const a = useCanvasActions();
  const name = useTopologyStore((s) => s.meta.name);
  const setMeta = useTopologyStore((s) => s.setMeta);
  const issueCount = useTopologyStore((s) => s.validationIssues.length);
  const fileRef = React.useRef<HTMLInputElement>(null);
  const [importing, setImporting] = React.useState(false);
  const [exportingDiagram, setExportingDiagram] = React.useState(false);
  const [pickingTemplate, setPickingTemplate] = React.useState(false);
  const [editingStory, setEditingStory] = React.useState(false);

  // Shortcuts are rebindable in Settings. Undo and redo stay out of text fields.
  const paletteCombo = useComboLabel("palette");
  useShortcut("save", () => void a.save());
  useShortcut("undo", () => useTopologyStore.getState().undo());
  useShortcut("redo", () => useTopologyStore.getState().redo());
  useShortcut("build", () => a.build());

  return (
    <div className="flex items-center gap-2 border-b border-border bg-background px-4 py-2 text-foreground">
      <Input
        value={name}
        onChange={(e) => setMeta({ name: e.target.value })}
        className="h-8 w-56 text-sm font-medium"
        aria-label="Lab name"
      />
      <TopologyMetaPopover />
      <div className="ml-auto flex items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          className="h-8"
          onClick={() => void a.validate()}
          disabled={a.validating}
        >
          <CheckCircle2 className="mr-1.5 h-4 w-4" />
          Validate
          {issueCount > 0 && (
            <span className="ml-1.5 inline-flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-semibold leading-none text-destructive-foreground">
              {issueCount}
            </span>
          )}
        </Button>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="outline"
              size="sm"
              className="h-8"
              aria-label="More actions"
            >
              <MoreHorizontal className="mr-1.5 h-4 w-4" />
              More
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-60">
            <DropdownMenuLabel>Topology</DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={a.newTopology}>
              <FilePlus2 className="h-4 w-4" />
              New topology
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => setPickingTemplate(true)}>
              <FileStack className="h-4 w-4" />
              Start from a template…
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => setEditingStory(true)}>
              <BookOpen className="h-4 w-4" />
              Scenario Story…
            </DropdownMenuItem>
            <DropdownMenuItem
              onSelect={() => void a.save()}
              disabled={a.saving}
            >
              {a.saving ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Save className="h-4 w-4" />
              )}
              Save topology
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => fileRef.current?.click()}>
              <Upload className="h-4 w-4" />
              Import JSON
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => setImporting(true)}>
              <Upload className="h-4 w-4" />
              Import from Vagrantfile, Compose or nmap…
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuLabel>Export</DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              onSelect={() => void a.generate()}
              disabled={a.generating}
            >
              {a.generating ? (
                <Hammer className="h-4 w-4 animate-pulse" />
              ) : (
                <Download className="h-4 w-4" />
              )}
              Generate Lab (.zip)
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => setExportingDiagram(true)}>
              <Download className="h-4 w-4" />
              Export diagram…
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={a.exportJson}>
              <FileJson className="h-4 w-4" />
              Export topology JSON
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={() => openCommandPalette()}>
              <CommandIcon className="h-4 w-4" />
              Command palette
              <Kbd className="ml-auto">{paletteCombo}</Kbd>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <input
          ref={fileRef}
          type="file"
          accept="application/json,.json"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void a.importJson(f);
            e.target.value = "";
          }}
        />

        <Button
          variant="outline"
          size="sm"
          className="h-8"
          onClick={() => void a.save()}
          disabled={a.saving}
        >
          {a.saving ? (
            <Loader2 className="mr-1.5 h-4 w-4 animate-spin" />
          ) : (
            <Save className="mr-1.5 h-4 w-4" />
          )}
          Save
        </Button>
        <Button
          size="sm"
          className="h-8 bg-primary text-primary-foreground hover:bg-primary/90"
          onClick={a.build}
        >
          <Play className="mr-1.5 h-4 w-4" />
          Generate lab
        </Button>
      </div>
      <ImportDialog open={importing} onClose={() => setImporting(false)} />
      <ExportDiagramDialog open={exportingDiagram} onClose={() => setExportingDiagram(false)} />
      <StartFromTemplateDialog open={pickingTemplate} onClose={() => setPickingTemplate(false)} />
      <ScenarioStoryDialog open={editingStory} onClose={() => setEditingStory(false)} />
      <CanvasClipboard />
    </div>
  );
}
