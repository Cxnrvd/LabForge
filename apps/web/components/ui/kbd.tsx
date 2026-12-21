import * as React from "react";

import { cn } from "@/lib/utils/cn";

export function Kbd({ className, ...props }: React.HTMLAttributes<HTMLElement>): React.ReactElement {
  return (
    <kbd
      className={cn(
        "inline-block rounded border border-b-2 border-line-2 bg-bg-2 px-[5px] py-px font-mono text-[11px] font-medium leading-[1.4] text-ink-dim",
        className,
      )}
      {...props}
    />
  );
}
