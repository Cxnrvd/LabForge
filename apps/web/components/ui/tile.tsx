import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface TileProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "title"> {
  label: string;
  value: React.ReactNode;
  /** Small line under the value, for example "2 running". */
  hint?: React.ReactNode;
  tone?: "default" | "ok" | "warn" | "bad";
}

const TONE = {
  default: "",
  ok: "text-[hsl(var(--ok))]",
  warn: "text-[hsl(var(--warn))]",
  bad: "text-destructive",
} as const;

/** Stat tile: label, big value, optional hint. Values come from real data, never fixed text. */
export function Tile({ label, value, hint, tone = "default", className, ...props }: TileProps): React.ReactElement {
  return (
    <div className={cn("rounded-lg border border-border bg-card p-4 text-card-foreground", className)} {...props}>
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className={cn("mt-1 text-2xl font-semibold tabular-nums leading-tight", TONE[tone])}>{value}</div>
      {hint !== undefined && hint !== null && <div className="mt-1 text-xs text-muted-foreground">{hint}</div>}
    </div>
  );
}
