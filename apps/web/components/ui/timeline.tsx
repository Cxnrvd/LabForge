import * as React from "react";

import { cn } from "@/lib/utils/cn";

export type TimelineKind = "step" | "detection" | "message" | "system" | "error";

const KIND: Record<TimelineKind, { dot: string; edge: string; label: string }> = {
  step: { dot: "bg-purple", edge: "border-l-purple", label: "Attacker step" },
  detection: { dot: "bg-teal", edge: "border-l-teal", label: "Detection" },
  message: { dot: "bg-pink", edge: "border-l-pink", label: "Message" },
  system: { dot: "bg-ink-mute", edge: "border-l-ink-mute", label: "System" },
  error: { dot: "bg-err", edge: "border-l-err", label: "Error" },
};

export interface TimelineItem {
  id: string;
  time: string;
  kind: TimelineKind;
  title: React.ReactNode;
  body?: React.ReactNode;
}

/** Event timeline. Each kind has a coloured edge and a visible kind label, so colour is never alone. */
export function Timeline({ items, className }: { items: readonly TimelineItem[]; className?: string }): React.ReactElement {
  return (
    <ol className={cn("flex flex-col", className)}>
      {items.map((it) => {
        const k = KIND[it.kind];
        return (
          <li key={it.id} className="group grid grid-cols-[72px_16px_minmax(0,1fr)] gap-2 pb-3">
            <time className="pt-[9px] text-right font-mono text-[11px] text-ink-mute">{it.time}</time>
            <span className="relative flex justify-center before:absolute before:-bottom-3 before:top-0 before:w-px before:bg-line-2 before:content-[''] group-last:before:bottom-1/2">
              <span className={cn("relative mt-[11px] size-[9px] rounded-full shadow-[0_0_0_3px_var(--bg)]", k.dot)} />
            </span>
            <div className={cn("min-w-0 rounded-lg border border-l-2 border-line bg-bg-1 px-3 py-2 text-xs", k.edge)}>
              <div className="text-[11px] text-ink-mute">{k.label}</div>
              <b className="block text-[13px] font-medium text-ink">{it.title}</b>
              {it.body}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
