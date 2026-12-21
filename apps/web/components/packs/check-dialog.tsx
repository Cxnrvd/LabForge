"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Dot } from "@/components/ui/dot";
import { api, type ApiError, type PackLibraryCheck } from "@/lib/api/client";

/** Splits "pack-id: message" so the id can be shown in mono. */
function splitProblem(p: string): { id: string; message: string } {
  const i = p.indexOf(":");
  return i > 0 ? { id: p.slice(0, i), message: p.slice(i + 1).trim() } : { id: "", message: p };
}

export function reportText(r: PackLibraryCheck): string {
  const head = `${r.packs} pack${r.packs === 1 ? "" : "s"}, ${r.problems.length} problem${r.problems.length === 1 ? "" : "s"}`;
  return [head, ...r.problems].join("\n");
}

/** 1.8: render every pack (or one) against a throwaway machine and list what is broken. */
export function CheckDialog({ open, packId, onClose }: { open: boolean; packId: string | null; onClose: () => void }): React.ReactElement {
  const run = useMutation<PackLibraryCheck, ApiError>({ mutationFn: () => api.checkPackLibrary(packId ?? undefined) });
  const [copied, setCopied] = React.useState(false);
  const { mutate, reset } = run;
  React.useEffect(() => {
    if (open) mutate();
    else reset();
  }, [open, packId, mutate, reset]);

  const copy = async (): Promise<void> => {
    if (!run.data) return;
    try {
      await navigator.clipboard.writeText(reportText(run.data));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  };

  const subject = packId ? `pack ${packId}` : "the pack library";
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="w-[640px] max-w-[calc(100vw-32px)]">
        <DialogHeader>
          <DialogTitle>{packId ? "Pack self-test" : "Check pack library"}</DialogTitle>
          <DialogDescription>Builds {packId ? "this pack" : "every pack"} against a throwaway machine, without starting anything, and reports what would break a lab.</DialogDescription>
        </DialogHeader>
        <div aria-live="polite" className="min-h-24">
          {run.isPending && (
            <p className="flex items-center gap-2 py-6 text-ink-mute">
              <Dot kind="spin" /> Checking {subject}…
            </p>
          )}
          {run.isError && (
            <Callout tone="bad" title="The check could not run">
              {run.error.detail}
            </Callout>
          )}
          {run.data && run.data.problems.length === 0 && (
            <Callout tone="ok" title={`${run.data.packs} pack${run.data.packs === 1 ? "" : "s"}, 0 problems`}>
              {packId ? "It renders" : "Every pack renders"} for each platform it supports.
            </Callout>
          )}
          {run.data && run.data.problems.length > 0 && (
            <>
              <Callout tone="bad" title={`${run.data.packs} pack${run.data.packs === 1 ? "" : "s"}, ${run.data.problems.length} problem${run.data.problems.length === 1 ? "" : "s"}`} />
              <ul className="m-0 mt-3 max-h-72 list-none space-y-1.5 overflow-auto p-0">
                {run.data.problems.map((p) => {
                  const { id, message } = splitProblem(p);
                  return (
                    <li key={p} className="rounded-md border border-line bg-bg-1 px-3 py-2 text-xs">
                      {id && <span className="mr-2 font-mono font-medium">{id}</span>}
                      <span className="text-ink-dim">{message}</span>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={copy} disabled={!run.data}>
            {copied ? "Copied" : "Copy report"}
          </Button>
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
