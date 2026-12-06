import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface ProgressProps extends React.HTMLAttributes<HTMLDivElement> {
  /** 0 to 100. Omit for an indeterminate bar (use it when real progress is not known). */
  value?: number;
  tone?: "default" | "ok" | "warn" | "bad";
  "aria-label": string;
}

const FILL = { default: "bg-foreground", ok: "bg-[hsl(var(--ok))]", warn: "bg-[hsl(var(--warn))]", bad: "bg-destructive" } as const;

export function Progress({ value, tone = "default", className, ...props }: ProgressProps): React.ReactElement {
  const known = typeof value === "number";
  const pct = known ? Math.min(100, Math.max(0, value)) : 0;
  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={known ? Math.round(pct) : undefined}
      className={cn("relative h-1.5 w-full overflow-hidden rounded-full bg-muted", className)}
      {...props}
    >
      {known ? (
        <div className={cn("h-full rounded-full transition-[width]", FILL[tone])} style={{ width: `${pct}%` }} />
      ) : (
        <div className={cn("absolute inset-y-0 w-1/3 animate-pulse rounded-full", FILL[tone])} style={{ left: "33%" }} />
      )}
    </div>
  );
}
