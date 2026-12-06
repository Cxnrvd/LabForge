"use client";

import * as React from "react";

import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { cn } from "@/lib/utils/cn";

export interface PopoverListItem {
  id: string;
  label: React.ReactNode;
  detail?: React.ReactNode;
  /** Right side action, for example a Fix button. */
  action?: React.ReactNode;
  tone?: "default" | "warn" | "bad" | "ok";
}

const DOT = { default: "bg-muted-foreground", warn: "bg-[hsl(var(--warn))]", bad: "bg-destructive", ok: "bg-[hsl(var(--ok))]" } as const;

/** A trigger that opens a list of rows. The canvas validation pill uses it. */
export function PopoverList({
  trigger,
  items,
  empty = "Nothing to show.",
  title,
  className,
}: {
  trigger: React.ReactNode;
  items: readonly PopoverListItem[];
  empty?: React.ReactNode;
  title?: React.ReactNode;
  className?: string;
}): React.ReactElement {
  return (
    <Popover>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent align="end" className={cn("w-80 p-0", className)}>
        {title && <div className="border-b border-border px-3 py-2 text-xs font-medium text-muted-foreground">{title}</div>}
        {items.length === 0 ? (
          <div className="px-3 py-4 text-sm text-muted-foreground">{empty}</div>
        ) : (
          <ul className="max-h-72 overflow-y-auto py-1">
            {items.map((it) => (
              <li key={it.id} className="flex items-start gap-2 px-3 py-2 text-sm">
                <span aria-hidden="true" className={cn("mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full", DOT[it.tone ?? "default"])} />
                <span className="min-w-0 flex-1">
                  <span className="block">{it.label}</span>
                  {it.detail && <span className="block text-xs text-muted-foreground">{it.detail}</span>}
                </span>
                {it.action}
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
