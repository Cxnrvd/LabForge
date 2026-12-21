"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { StepList, type Step } from "@/components/ui/step-list";
import { cn } from "@/lib/utils/cn";

/** Inline progress for builds, collections, imports and health checks: steps, elapsed time, ETA, cancel. */
export function JobProgress({
  steps,
  elapsed,
  eta,
  onCancel,
  failure,
  className,
}: {
  steps: readonly Step[];
  /** "8 min 38 s" */
  elapsed: string;
  /** "about 10 min left", only when it is known. */
  eta?: string;
  onCancel?: () => void;
  /** Log lines of the failed step. */
  failure?: React.ReactNode;
  className?: string;
}): React.ReactElement {
  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <StepList steps={steps} />
      {failure}
      <div className="-mx-4 -mb-4 mt-1 flex items-center justify-between gap-2 border-t border-line px-4 py-3">
        <span className="text-xs text-ink-mute">
          Elapsed {elapsed}
          {eta ? ` · ${eta}` : ""}
        </span>
        {onCancel && (
          <Button variant="ghost" size="sm" onClick={onCancel}>
            Cancel
          </Button>
        )}
      </div>
    </div>
  );
}

export interface BackgroundJob {
  id: string;
  title: string;
  /** 0 to 100 when known. */
  percent?: number;
  detail: string;
}

/** The pill in the top bar and the list it opens. */
export function JobsPill({ jobs }: { jobs: readonly BackgroundJob[] }): React.ReactElement | null {
  const [open, setOpen] = React.useState(false);
  const id = React.useId();
  if (jobs.length === 0) return null;
  return (
    <div className="relative">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className="inline-flex h-7 cursor-pointer items-center gap-2 rounded-full border border-line bg-bg-2 px-2.5 text-xs hover:border-line-2"
      >
        <span aria-hidden="true" className="lf-spin size-3 animate-spin rounded-full border-[1.5px] border-current border-r-transparent" />
        {jobs.length} {jobs.length === 1 ? "job" : "jobs"} running
      </button>
      {open && (
        <div id={id} className="absolute right-0 top-[calc(100%+6px)] z-40 w-[340px] rounded-lg border border-line-2 bg-bg-1 shadow-pop">
          {jobs.map((j) => (
            <div key={j.id} className="flex flex-col gap-1.5 border-t border-line px-3 py-2.5 first:border-t-0">
              <div className="flex items-center">
                <b className="flex-1 text-xs">{j.title}</b>
                {j.percent !== undefined && <span className="font-mono text-[11px] text-ink-mute">{Math.round(j.percent)}%</span>}
              </div>
              <Progress aria-label={j.title} value={j.percent} tone="warn" />
              <div className="text-[11px] text-ink-mute">{j.detail}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
