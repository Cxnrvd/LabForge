import * as React from "react";

import { cn } from "@/lib/utils/cn";

export function Kbd({ className, ...props }: React.HTMLAttributes<HTMLElement>): React.ReactElement {
  return (
    <kbd
      className={cn(
        "inline-flex h-5 min-w-5 items-center justify-center rounded border border-border bg-muted px-1.5 font-mono text-[10px] text-muted-foreground",
        className,
      )}
      {...props}
    />
  );
}
