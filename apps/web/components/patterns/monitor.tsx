import * as React from "react";

import { Dot } from "@/components/ui/dot";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils/cn";

/** 64 px lab header: name, state, provider, network, built time, then the lab actions on the right. */
export function MonitorHeader({ children, className }: { children: React.ReactNode; className?: string }): React.ReactElement {
  return (
    <div className={cn("flex min-h-16 flex-wrap items-center gap-3 border-b border-line px-6 py-3", className)}>{children}</div>
  );
}

/**
 * Three columns: a 280 px machine rail, the main view, and a 400 px
 * inspector that only takes space when something is selected.
 */
export function MonitorBody({
  rail,
  inspector,
  children,
}: {
  rail: React.ReactNode;
  inspector?: React.ReactNode;
  children: React.ReactNode;
}): React.ReactElement {
  return (
    <div className={cn("grid min-h-0 flex-1", inspector ? "grid-cols-[280px_minmax(0,1fr)_400px]" : "grid-cols-[280px_minmax(0,1fr)]")}>
      <div className="flex flex-col gap-2 overflow-auto border-r border-line bg-bg-1 p-3">{rail}</div>
      <div className="min-w-0 overflow-auto">{children}</div>
      {inspector && <aside className="flex flex-col gap-4 overflow-auto border-l border-line bg-bg-1 p-4">{inspector}</aside>}
    </div>
  );
}

interface MachineCardProps {
  hostname: string;
  ip?: string;
  /** Running machines pulse; stopped ones are a plain dot. */
  running: boolean;
  /** 0 to 100, from the heartbeat. Leave out when there is no reading. */
  cpu?: number;
  ram?: number;
  selected?: boolean;
  menu?: React.ReactNode;
  services?: React.ReactNode;
  onSelect?: () => void;
}

/** Machine card in the monitor rail. */
export function MachineCard({ hostname, ip, running, cpu, ram, selected, menu, services, onSelect }: MachineCardProps): React.ReactElement {
  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-lg border bg-bg px-3 py-2.5 hover:border-line-2",
        selected ? "border-info" : "border-line",
      )}
    >
      <div className="flex items-center gap-2">
        <Dot kind={running ? "pulse" : "solid"} className={running ? "text-ok" : "text-ink-mute"} title={running ? "Running" : "Stopped"} />
        <button type="button" onClick={onSelect} aria-pressed={selected} className="cursor-pointer font-mono text-[13px] font-semibold">
          {hostname}
        </button>
        {ip && <span className="font-mono text-xs text-ink-mute">{ip}</span>}
        <span className="flex-1" />
        {menu}
      </div>
      {(cpu !== undefined || ram !== undefined) && (
        <div className="flex items-center gap-1.5 text-[11px] text-ink-mute">
          {cpu !== undefined && (
            <>
              <span>CPU</span>
              <Progress aria-label={`${hostname} CPU`} value={cpu} className="w-14" />
              <span className="font-mono">{Math.round(cpu)}%</span>
            </>
          )}
          {ram !== undefined && (
            <>
              <span className="ml-2">RAM</span>
              <Progress aria-label={`${hostname} RAM`} value={ram} className="w-14" />
              <span className="font-mono">{Math.round(ram)}%</span>
            </>
          )}
        </div>
      )}
      {services && <div className="flex flex-wrap gap-1.5">{services}</div>}
    </div>
  );
}
