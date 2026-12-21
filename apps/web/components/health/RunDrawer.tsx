"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { StepList, type Step } from "@/components/ui/step-list";
import { api } from "@/lib/api/client";
import { whenShort } from "./format";

/** One run of one template: its steps and its log. Opens from a row of the table. */
export function RunDrawer({
  runId,
  onClose,
  onRunAgain,
  busy,
}: {
  runId: number | null;
  onClose: () => void;
  onRunAgain: (templateId: string) => void;
  busy: boolean;
}): React.ReactElement {
  const q = useQuery({ queryKey: ["health-run", runId], queryFn: () => api.healthRun(runId as number), enabled: runId !== null, retry: 0 });
  const run = q.data;
  const steps: Step[] = (run?.steps ?? []).map((s, i) => ({
    id: String(i),
    title: s.name,
    detail: s.state === "skipped" ? "Timed out" : s.state === "fail" ? s.detail : undefined,
    state: s.state === "done" ? "done" : s.state === "fail" ? "failed" : "todo",
    time: s.seconds < 0.1 ? "" : `${s.seconds.toFixed(1)} s`,
  }));
  return (
    <Sheet open={runId !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="flex w-[560px] max-w-full flex-col gap-4 overflow-auto">
        <SheetHeader>
          <SheetTitle>{run ? `${run.template_name}: run ${whenShort(run.started_at, new Date(0))}` : "Run"}</SheetTitle>
        </SheetHeader>
        {q.isError && <p className="text-sm text-err">Could not load this run.</p>}
        {run && (
          <>
            <StepList steps={steps} />
            <pre
              tabIndex={0}
              aria-label="Log"
              className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-bg-2 p-3 font-mono text-xs text-ink-dim"
            >
              {run.log || "No log lines."}
            </pre>
          </>
        )}
        <SheetFooter className="mt-auto">
          <Button variant="ghost" onClick={onClose}>Close</Button>
          <Button disabled={!run || busy} onClick={() => run && onRunAgain(run.template_id)}>Run this template again</Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}
