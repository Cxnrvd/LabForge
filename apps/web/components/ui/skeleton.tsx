import * as React from "react";

import { cn } from "@/lib/utils/cn";

/** Shimmering placeholder. Copy the layout of the thing it stands in for. */
function Skeleton({ className, ...props }: React.HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "relative block overflow-hidden rounded bg-bg-2 after:absolute after:inset-0 after:-translate-x-full after:animate-[lf-shimmer_1.4s_infinite] after:bg-[linear-gradient(90deg,transparent,var(--bg-3),transparent)]",
        className,
      )}
      {...props}
    />
  );
}

export { Skeleton };
