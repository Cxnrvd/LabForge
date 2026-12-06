import * as React from "react";
import { Check } from "lucide-react";

import { cn } from "@/lib/utils/cn";

export type StepState = "done" | "current" | "todo" | "failed";

export interface Step {
  id: string;
  title: React.ReactNode;
  detail?: React.ReactNode;
  state: StepState;
}

/** Vertical list of steps with a number or check marker. Used by the setup guide and build progress. */
export function StepList({ steps, className }: { steps: readonly Step[]; className?: string }): React.ReactElement {
  return (
    <ol className={cn("space-y-1", className)}>
      {steps.map((s, i) => (
        <li key={s.id} className="flex items-start gap-3 rounded-md px-2 py-2" aria-current={s.state === "current" ? "step" : undefined}>
          <span
            className={cn(
              "mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[11px] font-medium",
              s.state === "done" && "border-[hsl(var(--ok))] bg-[hsl(var(--ok))] text-background",
              s.state === "current" && "border-foreground bg-foreground text-background",
              s.state === "failed" && "border-destructive bg-destructive text-destructive-foreground",
              s.state === "todo" && "border-border text-muted-foreground",
            )}
          >
            {s.state === "done" ? <Check className="h-3 w-3" aria-label="done" /> : s.state === "failed" ? "!" : i + 1}
          </span>
          <span className="min-w-0">
            <span className={cn("block text-sm", s.state === "todo" ? "text-muted-foreground" : "font-medium")}>{s.title}</span>
            {s.detail && <span className="block text-xs text-muted-foreground">{s.detail}</span>}
          </span>
        </li>
      ))}
    </ol>
  );
}
