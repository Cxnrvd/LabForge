import * as React from "react";

import { cn } from "@/lib/utils/cn";

export type DotStyle = "solid" | "pulse" | "spin" | "hollow" | "half" | "dash";

const STYLE: Record<DotStyle, string> = {
  solid: "bg-current",
  pulse: "bg-current animate-[lf-pulse_1.6s_ease-out_infinite]",
  spin: "lf-spin animate-spin border-[1.5px] border-current border-r-transparent",
  hollow: "border-[1.5px] border-current",
  half: "border-[1.5px] border-current bg-[linear-gradient(90deg,currentColor_50%,transparent_50%)]",
  dash: "border-[1.5px] border-dashed border-current",
};

/**
 * Status dot. The shape carries the meaning so colour is never the only
 * signal: solid, half, hollow, dashed and spinning all read differently.
 * It takes its colour from `currentColor`.
 */
export function Dot({
  kind = "solid",
  className,
  title,
}: {
  kind?: DotStyle;
  className?: string;
  title?: string;
}): React.ReactElement {
  return (
    <span
      aria-hidden={title ? undefined : true}
      title={title}
      className={cn("inline-block size-2 shrink-0 rounded-full", STYLE[kind], className)}
    />
  );
}
