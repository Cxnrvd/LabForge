import * as React from "react";

import type { Tactic } from "@/lib/attack";
import { cn } from "@/lib/utils/cn";

/** ATT&CK tactic chip: a coloured edge plus the name, so colour is never the only signal. */
export function TacticChip({
  tactic,
  showTechnique = true,
  className,
}: {
  tactic: Tactic;
  showTechnique?: boolean;
  className?: string;
}): React.ReactElement {
  return (
    <span
      style={{ "--tc": `var(${tactic.color})` } as React.CSSProperties}
      className={cn(
        "inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-l-sm rounded-r border border-line border-l-[3px] border-l-[color:var(--tc)] bg-bg-2 px-1.5 text-[11px] leading-none text-ink-dim",
        className,
      )}
    >
      {tactic.label}
      {showTechnique && <span className="font-mono text-ink-mute">{tactic.technique}</span>}
    </span>
  );
}

/** A thin bar showing which tactics a lab or pack covers. */
export function TacticBar({ tactics, className }: { tactics: readonly Tactic[]; className?: string }): React.ReactElement {
  return (
    <div className={cn("flex h-1 gap-0.5", className)} aria-hidden="true">
      {tactics.map((t) => (
        <i key={t.id} className="block flex-1 rounded-sm" style={{ background: `var(${t.color})` }} />
      ))}
    </div>
  );
}
