import * as React from "react";
import { Check, X } from "lucide-react";

import { cn } from "@/lib/utils/cn";

export type StepState = "done" | "current" | "todo" | "failed";

export interface Step {
  id: string;
  title: React.ReactNode;
  detail?: React.ReactNode;
  state: StepState;
  /** How long it took, or has taken so far, such as "1 min 20 s". */
  time?: string;
}

/** Vertical list of steps. A number, a check, a spinner or a cross marks each, so state never relies on colour. */
export function StepList({ steps, className }: { steps: readonly Step[]; className?: string }): React.ReactElement {
  return (
    <ol className={cn("flex flex-col", className)}>
      {steps.map((s, i) => (
        <li
          key={s.id}
          aria-current={s.state === "current" ? "step" : undefined}
          className={cn(
            "relative grid grid-cols-[20px_1fr_auto] items-start gap-3 pb-3.5 last:pb-0",
            "[&:not(:last-child)]:before:absolute [&:not(:last-child)]:before:bottom-0.5 [&:not(:last-child)]:before:left-[9.5px] [&:not(:last-child)]:before:top-[22px] [&:not(:last-child)]:before:w-px [&:not(:last-child)]:before:bg-line-2 [&:not(:last-child)]:before:content-['']",
          )}
        >
          <span
            className={cn(
              "grid size-5 place-items-center rounded-full border border-line-2 bg-bg text-[10px] font-semibold text-ink-mute",
              s.state === "done" && "border-ok bg-ok-t text-ok",
              s.state === "current" && "border-warn text-warn",
              s.state === "failed" && "border-err bg-err-t text-err",
            )}
          >
            {s.state === "done" ? (
              <Check aria-label="done" className="size-3" />
            ) : s.state === "failed" ? (
              <X aria-label="failed" className="size-3" />
            ) : s.state === "current" ? (
              <span aria-label="in progress" className="lf-spin size-2.5 animate-spin rounded-full border-[1.5px] border-current border-r-transparent" />
            ) : (
              i + 1
            )}
          </span>
          <div className="min-w-0">
            <div className={cn("text-[13px] font-medium leading-5", s.state === "todo" && "text-ink-mute")}>{s.title}</div>
            {s.detail && <div className="text-xs text-ink-mute">{s.detail}</div>}
          </div>
          <span className="font-mono text-xs text-ink-mute">{s.time}</span>
        </li>
      ))}
    </ol>
  );
}
