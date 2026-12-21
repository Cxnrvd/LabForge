import * as React from "react";
import { cn } from "@/lib/utils/cn";

/** CVSS score pill. 9.0 and up is critical, 7.0 high, 4.0 medium. */
export function SeverityPill({ score, className }: { score: number; className?: string }): React.ReactElement {
  const tone =
    score >= 9
      ? "bg-err-t text-err-fg"
      : score >= 7
        ? "bg-[color-mix(in_srgb,var(--t-exec)_16%,transparent)] text-[color-mix(in_srgb,var(--t-exec)_55%,var(--ink))]"
        : score >= 4
          ? "bg-warn-t text-warn-fg"
          : "bg-mute-t text-ink-mute";
  const word = score >= 9 ? "critical" : score >= 7 ? "high" : score >= 4 ? "medium" : "low";
  return (
    <span
      title={`CVSS ${score.toFixed(1)}, ${word}`}
      className={cn("inline-grid h-5 min-w-[34px] place-items-center rounded px-1.5 font-mono text-[11px] font-semibold", tone, className)}
    >
      {score.toFixed(1)}
    </span>
  );
}

const VB = {
  error: { c: "bg-err", word: "error" },
  warn: { c: "bg-warn !text-black", word: "warning" },
  info: { c: "bg-info", word: "note" },
} as const;

/** Count badge for validation results. The number and the label carry the meaning. */
export function ValidationBadge({ kind, count, className }: { kind: keyof typeof VB; count: number; className?: string }): React.ReactElement {
  const v = VB[kind];
  return (
    <span
      aria-label={`${count} ${v.word}${count === 1 ? "" : "s"}`}
      className={cn("inline-grid h-4 min-w-4 place-items-center rounded-full px-1 text-[10px] font-bold text-primary-ink", v.c, className)}
    >
      {count}
    </span>
  );
}
