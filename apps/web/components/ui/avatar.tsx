import * as React from "react";

import { cn } from "@/lib/utils/cn";

/** Initials in a circle. Decorative: the name always appears in text beside it. */
export function Avatar({ initials, size = "default", className }: { initials: string; size?: "default" | "lg"; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-grid shrink-0 place-items-center rounded-full border border-line-2 bg-bg-3 font-semibold text-ink",
        size === "lg" ? "size-8 text-xs" : "size-6 text-[10px]",
        className,
      )}
    >
      {initials}
    </span>
  );
}
