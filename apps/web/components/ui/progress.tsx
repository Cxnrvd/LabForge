import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface ProgressProps extends React.HTMLAttributes<HTMLDivElement> {
  /** 0 to 100. Omit for an indeterminate bar (use it when real progress is not known). */
  value?: number;
  tone?: "default" | "ok" | "warn" | "bad" | "info";
  "aria-label": string;
}

const FILL = { default: "bg-ok", ok: "bg-ok", warn: "bg-warn", bad: "bg-err", info: "bg-info" } as const;

/** 4 px bar. */
export function Progress({ value, tone = "default", className, ...props }: ProgressProps): React.ReactElement {
  const known = typeof value === "number";
  const pct = known ? Math.min(100, Math.max(0, value)) : 0;
  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={known ? Math.round(pct) : undefined}
      className={cn("relative h-1 w-full overflow-hidden rounded-full bg-bg-3", className)}
      {...props}
    >
      {known ? (
        <i className={cn("block h-full rounded-full", FILL[tone])} style={{ width: `${pct}%` }} />
      ) : (
        <i className={cn("absolute inset-y-0 left-1/3 block w-1/3 animate-pulse rounded-full", FILL[tone])} />
      )}
    </div>
  );
}

/** Bar with a mono caption on the right, such as "3.2 GB of 50 GB". */
export function ProgressRow({ caption, ...props }: ProgressProps & { caption: React.ReactNode }): React.ReactElement {
  return (
    <div className="flex items-center gap-2.5">
      <Progress {...props} className={cn("flex-1", props.className)} />
      <span className="font-mono text-xs text-ink-mute">{caption}</span>
    </div>
  );
}

/** Circular progress, 36 px. */
export function Ring({ value, tone = "ok", label }: { value: number; tone?: "ok" | "warn" | "bad"; label: string }): React.ReactElement {
  const c = tone === "ok" ? "var(--ok)" : tone === "warn" ? "var(--warn)" : "var(--err)";
  const pct = Math.min(100, Math.max(0, value));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(pct)}
      className="relative grid size-9 shrink-0 place-items-center rounded-full"
      style={{ background: `conic-gradient(${c} ${pct}%, var(--bg-3) 0)` }}
    >
      <span className="absolute inset-1 rounded-full bg-bg-1" />
      <span className="relative font-mono text-[10px] font-semibold">{Math.round(pct)}</span>
    </div>
  );
}

/** Stacked bar of parts, 8 px. Every part needs a label for screen readers. */
export function SegmentedBar({
  parts,
  label,
}: {
  parts: readonly { value: number; tone: "ok" | "warn" | "bad" | "info" | "mute"; label: string }[];
  label: string;
}): React.ReactElement {
  const total = parts.reduce((n, p) => n + p.value, 0) || 1;
  const bg = { ok: "bg-ok", warn: "bg-warn", bad: "bg-err", info: "bg-info", mute: "bg-ink-faint" } as const;
  return (
    <div role="img" aria-label={`${label}: ${parts.map((p) => `${p.value} ${p.label}`).join(", ")}`} className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-bg-3">
      {parts.map((p) => (
        <i key={p.label} className={cn("block h-full", bg[p.tone])} style={{ width: `${(p.value / total) * 100}%` }} />
      ))}
    </div>
  );
}
