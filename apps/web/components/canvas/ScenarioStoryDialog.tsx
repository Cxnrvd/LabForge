"use client";

import * as React from "react";
import { Plus, Trash2, GripVertical } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useTopologyStore } from "@/lib/store/topology-store";
import type { LabConfig } from "@labforge/schema";

type Story = NonNullable<LabConfig["story"]>;
type Stage = Story["stages"][number];

// Lightweight textarea — the shadcn Textarea isn't in this project.
const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className = "", ...rest }, ref) {
    return (
      <textarea
        ref={ref}
        className={`flex w-full rounded-md border border-line bg-bg-1 px-2 py-1.5 text-sm placeholder:text-ink-mute focus:outline-none focus:ring-1 focus:ring-accent-fg disabled:opacity-60 ${className}`}
        {...rest}
      />
    );
  },
);

const TECH_RE = /^T\d{4}(\.\d{3})?$/;

function emptyStory(): Story {
  return {
    slug: "new-story",
    headline: "A new incident",
    stages: [
      { index: 1, title: "Stage 1", narrative: "", techniques: [], detect_hint: "", expect: [], steps: [], artefacts: [] },
    ],
    source_url: "",
    source_title: "",
    authors: [],
    prerequisites: [],
  };
}

function nodesPinnedTo(stageIndex: number): string[] {
  const nodes = useTopologyStore.getState().nodes;
  const names: string[] = [];
  for (const n of nodes) {
    if (n.type === "zone") continue;
    const cfg = (n.data as { topologyNode?: { config?: { attack_stage?: number | null; hostname?: string } } }).topologyNode?.config;
    if (cfg && cfg.attack_stage === stageIndex) names.push(cfg.hostname ?? n.id);
  }
  return names;
}

/**
 * Lab-level Scenario Story composer. Edits meta.story in place; the next Save topology
 * commits it. See docs/design/canvas-attack-paths.md for the UX decisions.
 */
export function ScenarioStoryDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}): React.ReactElement {
  const storyFromStore = useTopologyStore((s) => s.meta.story);
  const setMeta = useTopologyStore((s) => s.setMeta);
  const [draft, setDraft] = React.useState<Story | null>(storyFromStore ?? null);

  React.useEffect(() => {
    if (open) setDraft(storyFromStore ?? null);
  }, [open, storyFromStore]);

  const hasBadTechnique = React.useMemo(() => {
    if (!draft) return false;
    return draft.stages.some((s) => s.techniques.some((t) => !TECH_RE.test(t)));
  }, [draft]);

  const commit = (): void => {
    if (hasBadTechnique) return;
    setMeta({ story: draft });
    onClose();
  };

  const attach = (): void => setDraft(emptyStory());
  const detach = (): void => setDraft(null);

  const setStage = (i: number, patch: Partial<Stage>): void => {
    if (!draft) return;
    setDraft({ ...draft, stages: draft.stages.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  };

  const addStage = (): void => {
    if (!draft) return;
    const nextIndex = Math.max(0, ...draft.stages.map((s) => s.index)) + 1;
    setDraft({
      ...draft,
      stages: [...draft.stages, { index: nextIndex, title: `Stage ${nextIndex}`, narrative: "", techniques: [], detect_hint: "", expect: [], steps: [], artefacts: [] }],
    });
  };

  const removeStage = (i: number): void => {
    if (!draft) return;
    if (draft.stages.length <= 1) return;
    setDraft({ ...draft, stages: draft.stages.filter((_, j) => j !== i) });
  };

  const moveStage = (i: number, dir: -1 | 1): void => {
    if (!draft) return;
    const j = i + dir;
    if (j < 0 || j >= draft.stages.length) return;
    const stages = [...draft.stages];
    [stages[i], stages[j]] = [stages[j]!, stages[i]!];
    setDraft({ ...draft, stages });
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>Scenario Story</DialogTitle>
          <DialogDescription>
            A staged narrative over this topology. Pinned nodes (set attack_stage on the box) advance
            with the story. Techniques follow the T1234 / T1234.001 ATT&amp;CK pattern.
          </DialogDescription>
        </DialogHeader>
        {!draft ? (
          <div className="rounded-md border border-dashed border-line bg-elev p-6 text-center">
            <p className="text-sm text-ink-dim">
              This topology has no story yet. Attach one, then click a box and pin it to a stage on the Attack tab.
            </p>
            <Button className="mt-3" onClick={attach}>Attach a story</Button>
          </div>
        ) : (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <Label htmlFor="story-slug" className="text-xs">Slug</Label>
                <Input
                  id="story-slug"
                  value={draft.slug}
                  onChange={(e) => setDraft({ ...draft, slug: e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-") })}
                  className="h-8 font-mono text-xs"
                />
              </div>
              <div>
                <Label htmlFor="story-headline" className="text-xs">Headline</Label>
                <Input
                  id="story-headline"
                  value={draft.headline}
                  onChange={(e) => setDraft({ ...draft, headline: e.target.value.slice(0, 120) })}
                  className="h-8"
                />
              </div>
            </div>
            <div className="max-h-[50vh] space-y-3 overflow-y-auto pr-1">
              {draft.stages.map((stage, i) => {
                const badTechs = stage.techniques.filter((t) => !TECH_RE.test(t));
                const pinned = nodesPinnedTo(stage.index);
                return (
                  <div key={i} className="rounded-md border border-line bg-elev p-3">
                    <div className="mb-2 flex items-center gap-2">
                      <GripVertical className="h-4 w-4 text-ink-mute" aria-hidden="true" />
                      <span className="text-xs font-mono text-ink-mute">#{stage.index}</span>
                      <Input
                        value={stage.title}
                        onChange={(e) => setStage(i, { title: e.target.value.slice(0, 96) })}
                        className="h-7 flex-1 text-sm font-medium"
                      />
                      <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => moveStage(i, -1)} disabled={i === 0}>↑</Button>
                      <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onClick={() => moveStage(i, 1)} disabled={i === draft.stages.length - 1}>↓</Button>
                      <Button size="sm" variant="ghost" className="h-7 w-7 p-0" aria-label="Remove" onClick={() => removeStage(i)} disabled={draft.stages.length <= 1}>
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                    <Textarea
                      value={stage.narrative}
                      onChange={(e) => setStage(i, { narrative: e.target.value.slice(0, 1024) })}
                      placeholder="What the attacker does at this stage, and what the SOC sees."
                      className="min-h-16 text-xs"
                    />
                    <div className="mt-2 grid gap-2 sm:grid-cols-2">
                      <div>
                        <Label className="text-[11px] text-ink-mute">ATT&amp;CK techniques (comma-separated)</Label>
                        <Input
                          value={stage.techniques.join(", ")}
                          onChange={(e) => setStage(i, { techniques: e.target.value.split(",").map((s) => s.trim()).filter(Boolean).slice(0, 16) })}
                          placeholder="T1546.011, T1070.006"
                          className="h-7 font-mono text-[11px]"
                        />
                        {badTechs.length > 0 && (
                          <p className="mt-1 text-[11px] text-err-fg">Bad format: {badTechs.join(", ")}</p>
                        )}
                      </div>
                      <div>
                        <Label className="text-[11px] text-ink-mute">Expected artefacts (comma-separated)</Label>
                        <Input
                          value={stage.expect.join(", ")}
                          onChange={(e) => setStage(i, { expect: e.target.value.split(",").map((s) => s.trim()).filter(Boolean).slice(0, 16) })}
                          placeholder="/etc/ld.so.preload, /tmp/libaudit.cpp"
                          className="h-7 font-mono text-[11px]"
                        />
                      </div>
                    </div>
                    <div className="mt-2">
                      <Label className="text-[11px] text-ink-mute">Detect hint (shown to the student)</Label>
                      <Textarea
                        value={stage.detect_hint}
                        onChange={(e) => setStage(i, { detect_hint: e.target.value.slice(0, 512) })}
                        className="min-h-12 text-xs"
                      />
                    </div>
                    <p className="mt-2 text-[11px] text-ink-mute">
                      Pinned boxes: {pinned.length === 0 ? "none" : pinned.join(", ")}
                    </p>
                  </div>
                );
              })}
            </div>
            <div className="flex items-center justify-between">
              <Button variant="outline" size="sm" onClick={addStage}><Plus className="mr-1 h-4 w-4" /> Add stage</Button>
              <Button variant="ghost" size="sm" className="text-err-fg" onClick={detach}>Remove story</Button>
            </div>
          </div>
        )}
        <DialogFooter>
          {hasBadTechnique && (
            <span className="mr-auto self-center text-xs text-err-fg">Fix the ATT&amp;CK ids before applying.</span>
          )}
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={commit} disabled={!!draft && hasBadTechnique}>Apply</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
