"use client";

import * as React from "react";
import { Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import type { Tabletop, TabletopDraft } from "@/lib/api/client";
import { parseOffset } from "@/lib/chaos-plan";
import { draftProblem, minutesText, toDraft, type EditRow } from "@/lib/tabletop";

const area = "min-h-[72px] w-full rounded-md border border-line bg-bg-1 px-3 py-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-info";

/** Write or change a tabletop exercise: a title, the messages with their times, and discussion prompts. */
export function TabletopEditor({
  open,
  initial,
  busy,
  error,
  onClose,
  onSave,
}: {
  open: boolean;
  initial: Tabletop | null;
  busy: boolean;
  error: string | null;
  onClose: () => void;
  onSave: (d: TabletopDraft) => void;
}): React.ReactElement {
  const [title, setTitle] = React.useState("");
  const [description, setDescription] = React.useState("");
  const [prompts, setPrompts] = React.useState("");
  const [rows, setRows] = React.useState<EditRow[]>([]);
  React.useEffect(() => {
    if (!open) return;
    setTitle(initial?.title ?? "");
    setDescription(initial?.description ?? "");
    setPrompts((initial?.prompts ?? []).join("\n"));
    setRows(initial ? initial.messages.map((m) => ({ id: m.id, title: m.title, body: m.body, at: minutesText(m.at) })) : [{ title: "", body: "", at: "0" }]);
  }, [open, initial]);
  const problem = draftProblem(title, rows);
  const set = (i: number, patch: Partial<EditRow>): void => setRows((r) => r.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[90vh] max-w-2xl overflow-auto">
        <DialogHeader>
          <DialogTitle>{initial ? "Edit tabletop exercise" : "New tabletop exercise"}</DialogTitle>
          <DialogDescription>No lab is started. You send each message when the room is ready, and write down what the team decides.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="tt-title">Title</Label>
            <Input id="tt-title" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="tt-desc">Description</Label>
            <Input id="tt-desc" value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <fieldset className="grid gap-2">
            <legend className="mb-1 text-sm font-medium">Messages</legend>
            {rows.map((r, i) => (
              <div key={r.id ?? `new-${i}`} className="grid gap-2 rounded-md border border-line bg-bg-1 p-3">
                <div className="flex gap-2">
                  <Input aria-label={`Message ${i + 1} title`} placeholder="Title" value={r.title} onChange={(e) => set(i, { title: e.target.value })} />
                  <Input aria-label={`Message ${i + 1} time in minutes`} className="w-28" placeholder="Minutes" value={r.at} onChange={(e) => set(i, { at: e.target.value })} aria-invalid={parseOffset(r.at) === null} />
                  <Button variant="ghost" size="icon" aria-label={`Remove message ${i + 1}`} disabled={rows.length === 1} onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>
                    <Trash2 aria-hidden="true" />
                  </Button>
                </div>
                <textarea aria-label={`Message ${i + 1} text`} className={area} placeholder="What the team reads" value={r.body} onChange={(e) => set(i, { body: e.target.value })} />
              </div>
            ))}
            <Button variant="ghost" size="sm" className="justify-self-start" disabled={rows.length >= 60} onClick={() => setRows((x) => [...x, { title: "", body: "", at: x.length ? x[x.length - 1]!.at : "0" }])}>
              <Plus aria-hidden="true" /> Add message
            </Button>
          </fieldset>
          <div className="grid gap-1.5">
            <Label htmlFor="tt-prompts">Discussion prompts (one per line)</Label>
            <textarea id="tt-prompts" className={area} value={prompts} onChange={(e) => setPrompts(e.target.value)} />
          </div>
          {(problem || error) && <p role="alert" className="text-sm text-err-fg">{error ?? problem}</p>}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={!!problem} loading={busy} loadingLabel="Saving" onClick={() => onSave(toDraft(title, description, prompts, rows))}>
            {initial ? "Save changes" : "Create exercise"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
