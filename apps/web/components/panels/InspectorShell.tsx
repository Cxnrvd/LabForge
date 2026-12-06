"use client";

import * as React from "react";
import { X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils/cn";

interface InspectorShellProps {
  /** Accessible name, for example "Node inspector". */
  label: string;
  icon?: React.ReactNode;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  badge?: React.ReactNode;
  onClose: () => void;
  footer?: React.ReactNode;
  /** Optional strip under the header (tabs). Not scrolled. */
  tabs?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}

/** Docked right column used by the node and edge inspectors. */
export function InspectorShell({ label, icon, title, subtitle, badge, onClose, footer, tabs, children, className }: InspectorShellProps): React.ReactElement {
  return (
    <aside aria-label={label} className={cn("flex h-full w-[340px] shrink-0 xl:w-[380px] flex-col border-l border-border bg-background", className)}>
      <header className="flex items-center gap-3 border-b border-border px-4 py-3">
        {icon && <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-muted">{icon}</div>}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h2 className="truncate text-sm font-semibold">{title}</h2>
            {badge}
          </div>
          {subtitle && <p className="truncate text-xs text-muted-foreground">{subtitle}</p>}
        </div>
        <Button variant="ghost" size="icon" className="h-8 w-8" onClick={onClose} aria-label="Close inspector">
          <X className="h-4 w-4" />
        </Button>
      </header>
      {tabs}
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4">{children}</div>
      {footer && <footer className="flex items-center gap-2 border-t border-border px-4 py-3">{footer}</footer>}
    </aside>
  );
}
