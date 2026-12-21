"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { clashTitle, reviewProblems, type PastePlan, type Pasted } from "@/lib/canvas/paste";

type Mode = "auto" | "review";

/** Pasting would reuse names or addresses that are taken. Re-number them, or choose each one. */
export function PasteDialog({
  plan,
  labName,
  existing,
  onPaste,
  onClose,
}: {
  plan: PastePlan | null;
  labName: string;
  existing: { hostname: string; ip: string }[];
  onPaste: (items: Pasted[]) => void;
  onClose: () => void;
}): React.ReactElement {
  const [mode, setMode] = React.useState<Mode>("auto");
  const [rows, setRows] = React.useState<Pasted[]>([]);
  React.useEffect(() => {
    if (plan) {
      setMode("auto");
      setRows(plan.items.map((i) => ({ ...i })));
    }
  }, [plan]);
  if (!plan) return <Dialog open={false} onOpenChange={() => undefined}><DialogContent /></Dialog>;

  const problems = mode === "review" ? reviewProblems(rows, existing) : {};
  const blocked = Object.keys(problems).length > 0;
  const count = plan.items.length;
  const sample = plan.clashes.slice(0, 2).map((c) => `${c.from} becomes ${c.to}`).join(", ");
  const edit = (i: number, patch: Partial<Pasted>): void => setRows((r) => r.map((x, k) => (k === i ? { ...x, ...patch } : x)));

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{clashTitle(plan.clashes)}</DialogTitle>
          <DialogDescription>
            Pasting {count} {count === 1 ? "machine" : "machines"} into {labName || "this lab"} would reuse names and addresses that are already taken.
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-2" role="radiogroup" aria-label="How to fix the clashes">
          <label className="flex cursor-pointer items-start gap-2 rounded-md border border-line p-3 text-sm has-[:checked]:border-primary">
            <input type="radio" name="paste-mode" className="mt-1" checked={mode === "auto"} onChange={() => setMode("auto")} />
            <span>
              <span className="font-medium">Keep and re-number automatically</span>
              <span className="block text-xs text-muted-foreground">{sample}{plan.clashes.length > 2 ? " …" : ""}</span>
            </span>
          </label>
          <label className="flex cursor-pointer items-start gap-2 rounded-md border border-line p-3 text-sm has-[:checked]:border-primary">
            <input type="radio" name="paste-mode" className="mt-1" checked={mode === "review"} onChange={() => setMode("review")} />
            <span>
              <span className="font-medium">Review each</span>
              <span className="block text-xs text-muted-foreground">Choose a new name and IP for each clash</span>
            </span>
          </label>
        </div>
        {mode === "review" && (
          <div className="grid max-h-64 gap-2 overflow-y-auto" aria-label="New names and addresses">
            {rows.map((r, i) => (
              <div key={r.sourceId} className="grid gap-1">
                <div className="flex gap-2">
                  <Input aria-label={`Name for machine ${i + 1}`} value={r.hostname} onChange={(e) => edit(i, { hostname: e.target.value })} className="font-mono" />
                  <Input aria-label={`IP for machine ${i + 1}`} value={r.ip} onChange={(e) => edit(i, { ip: e.target.value })} className="w-36 font-mono" />
                </div>
                {problems[i] && <span className="text-xs text-danger" role="alert">{problems[i]}</span>}
              </div>
            ))}
          </div>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={blocked} onClick={() => onPaste(mode === "auto" ? plan.items : rows)}>
            Paste {count} {count === 1 ? "machine" : "machines"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
