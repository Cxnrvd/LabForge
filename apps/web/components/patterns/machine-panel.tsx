"use client";

import * as React from "react";
import { ChevronRight, GripVertical } from "lucide-react";

import { cn } from "@/lib/utils/cn";

/** 360 px panel on the right of the canvas. */
export function MachinePanel({ children, className, ...props }: React.HTMLAttributes<HTMLElement>): React.ReactElement {
  return (
    <aside
      className={cn("flex min-h-0 w-[360px] max-w-full flex-col rounded-2xl border border-line bg-elev", className)}
      {...props}
    >
      {children}
    </aside>
  );
}

/** Icon, editable name, role chip and a menu. Pass the pieces as children. */
export function MachinePanelHeader({ children, className }: { children: React.ReactNode; className?: string }): React.ReactElement {
  return <div className={cn("flex items-center gap-2.5 border-b border-line px-4 py-3", className)}>{children}</div>;
}

export function MachinePanelBody({ children, className }: { children: React.ReactNode; className?: string }): React.ReactElement {
  return <div className={cn("min-h-0 flex-1 overflow-auto", className)}>{children}</div>;
}

/** The strip of issues for this machine, at the top of the panel. */
export function IssueStrip({ children }: { children: React.ReactNode }): React.ReactElement {
  return <div className="flex flex-col gap-2 border-b border-line px-4 py-3">{children}</div>;
}

interface PanelSectionProps {
  title: string;
  count?: number;
  /** Controlled open state. The caller remembers which sections are open per user. */
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children?: React.ReactNode;
}

/** Accordion row with an optional count badge. */
export function PanelSection({ title, count, open, onOpenChange, children }: PanelSectionProps): React.ReactElement {
  const id = React.useId();
  return (
    <div className="border-b border-line">
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => onOpenChange(!open)}
          className="flex h-10 w-full cursor-pointer items-center gap-2 px-4 text-left text-[13px] font-semibold hover:bg-bg-2"
        >
          <ChevronRight aria-hidden="true" className={cn("size-4 text-ink-mute transition-transform duration-100", open && "rotate-90")} />
          <span className="flex-1">{title}</span>
          {count !== undefined && (
            <span className="rounded-full border border-line bg-bg-2 px-1.5 text-[11px] font-medium leading-4 text-ink-mute">{count}</span>
          )}
        </button>
      </h3>
      {open && (
        <div id={id} className="flex flex-col gap-3 px-4 pb-4 pt-1">
          {children}
        </div>
      )}
    </div>
  );
}

/** One pack on the machine: a drag handle, fidelity dot, name, version and actions. Expand for its settings. */
export function PackRow({
  fidelityMark,
  name,
  version,
  actions,
  children,
}: {
  fidelityMark: React.ReactNode;
  name: string;
  version?: string;
  actions?: React.ReactNode;
  children?: React.ReactNode;
}): React.ReactElement {
  return (
    <div className="group rounded-md border border-line bg-bg">
      <div className="flex min-h-9 items-center gap-2 px-2 py-1.5">
        <GripVertical aria-hidden="true" className="size-4 cursor-grab text-ink-faint opacity-0 group-hover:opacity-100 group-focus-within:opacity-100" />
        {fidelityMark}
        <b className="flex-1 truncate text-xs">{name}</b>
        {version && <span className="font-mono text-[11px] text-ink-mute">{version}</span>}
        {actions}
      </div>
      {children && <div className="flex flex-col gap-2.5 border-t border-line p-3">{children}</div>}
    </div>
  );
}
