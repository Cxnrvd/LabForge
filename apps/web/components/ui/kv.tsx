import * as React from "react";

import { cn } from "@/lib/utils/cn";

/** Key-value list: a 150 px label column and the values. */
export function KeyValue({
  items,
  className,
}: {
  items: readonly { label: React.ReactNode; value: React.ReactNode }[];
  className?: string;
}): React.ReactElement {
  return (
    <dl className={cn("grid grid-cols-[150px_minmax(0,1fr)] gap-x-4 gap-y-2 text-[13px]", className)}>
      {items.map((it, i) => (
        <React.Fragment key={i}>
          <dt className="text-xs text-ink-mute">{it.label}</dt>
          <dd className="min-w-0">{it.value}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}
