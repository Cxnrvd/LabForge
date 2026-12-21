import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface TileProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "title"> {
  label: string;
  value: React.ReactNode;
  /** Small line under the value, for example "Built 2 h ago". */
  hint?: React.ReactNode;
  tone?: "default" | "ok" | "warn" | "bad";
  /** Optional sparkline drawn from real samples. */
  spark?: readonly number[];
}

const TONE = { default: "", ok: "text-ok", warn: "text-warn", bad: "text-err" } as const;

/** Stat tile: one number, one hint, an optional sparkline. Values come from real data. */
export function Tile({ label, value, hint, tone = "default", spark, className, ...props }: TileProps): React.ReactElement {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1 rounded-lg border border-line bg-elev p-4", className)} {...props}>
      <div className="text-[11px] font-semibold uppercase tracking-[.04em] text-ink-mute">{label}</div>
      <div className={cn("text-2xl font-semibold leading-tight tabular-nums", TONE[tone])}>{value}</div>
      {hint !== undefined && hint !== null && <div className="text-xs text-ink-mute">{hint}</div>}
      {spark && spark.length > 1 && <Sparkline values={spark} className="mt-1 h-8 text-info" />}
    </div>
  );
}

export function Sparkline({ values, className }: { values: readonly number[]; className?: string }): React.ReactElement {
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${30 - ((v - min) / span) * 28}`).join(" ");
  return (
    <svg viewBox="0 0 100 32" preserveAspectRatio="none" className={cn("block w-full", className)} aria-hidden="true">
      <polyline points={pts} fill="none" stroke="currentColor" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
