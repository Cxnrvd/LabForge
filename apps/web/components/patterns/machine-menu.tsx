"use client";

import * as React from "react";
import {
  GitCompare,
  Camera,
  Download,
  FlaskConical,
  HardDrive,
  History,
  KeyRound,
  ListTree,
  MemoryStick,
  Monitor,
  Package,
  Play,
  RefreshCw,
  RotateCw,
  Square,
  Terminal,
  Trash2,
  Upload,
  Zap,
} from "lucide-react";

import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  MenuShortcut,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils/cn";

export type MachineAction =
  | "console"
  | "copy-ssh"
  | "compare"
  | "credentials"
  | "upload"
  | "download"
  | "memory-dump"
  | "disk-image"
  | "triage"
  | "processes"
  | "atomic"
  | "fault"
  | "snapshot"
  | "restore"
  | "reprovision"
  | "restart"
  | "start"
  | "stop"
  | "remove";

export interface MachineMenuTarget {
  hostname: string;
  running: boolean;
  os: "linux" | "windows" | "other";
}

interface Entry {
  action: MachineAction;
  label: string;
  Icon: React.ComponentType<{ className?: string }>;
  shortcut?: string;
  /** Returns the reason this item cannot be used, or null when it can. */
  blocked?: (m: MachineMenuTarget) => string | null;
  danger?: boolean;
}

const needsRunning = (m: MachineMenuTarget): string | null => (m.running ? null : "Machine is stopped");

/**
 * One menu everywhere a machine appears: the monitor card, a right-click
 * on the topology and the machine detail. Unavailable items stay visible
 * and say why on hover.
 */
function groups(m: MachineMenuTarget): Entry[][] {
  return [
    [
      m.os === "windows"
        ? { action: "console", label: "Open console (RDP)", Icon: Monitor, shortcut: "O", blocked: needsRunning }
        : { action: "console", label: "Open console (SSH)", Icon: Terminal, shortcut: "O", blocked: needsRunning },
      {
        action: "copy-ssh",
        label: "Copy SSH command",
        Icon: Terminal,
        shortcut: "⇧C",
        blocked: (t) => (t.os === "windows" ? "Linux only" : needsRunning(t)),
      },
      { action: "credentials", label: "Show credentials", Icon: KeyRound },
    ],
    [
      { action: "upload", label: "Upload file…", Icon: Upload, blocked: needsRunning },
      { action: "download", label: "Download file…", Icon: Download, blocked: needsRunning },
    ],
    [
      { action: "memory-dump", label: "Memory dump", Icon: MemoryStick, blocked: needsRunning },
      { action: "disk-image", label: "Disk image", Icon: HardDrive },
      { action: "triage", label: "Triage collection", Icon: Package, blocked: needsRunning },
      { action: "processes", label: "Process list", Icon: ListTree, blocked: needsRunning },
    ],
    [
      { action: "atomic", label: "Run Atomic test…", Icon: FlaskConical, blocked: needsRunning },
      { action: "fault", label: "Inject fault…", Icon: Zap, blocked: needsRunning },
    ],
    [
      { action: "snapshot", label: "Snapshot…", Icon: Camera, shortcut: "⌘S" },
      { action: "restore", label: "Restore snapshot…", Icon: History },
      { action: "compare", label: "Compare snapshots…", Icon: GitCompare },
      { action: "reprovision", label: "Re-run provisioning", Icon: RefreshCw, blocked: needsRunning },
      { action: "restart", label: "Restart", Icon: RotateCw, blocked: needsRunning },
      m.running
        ? { action: "stop", label: "Stop", Icon: Square }
        : { action: "start", label: "Start", Icon: Play },
    ],
    [{ action: "remove", label: "Remove from lab", Icon: Trash2, danger: true }],
  ];
}

interface MachineActionMenuProps {
  machine: MachineMenuTarget;
  onAction: (action: MachineAction) => void;
  /** Actions this app cannot do yet, with the reason shown on hover. They stay in the menu, disabled. */
  unavailable?: Partial<Record<MachineAction, string>>;
  /** The trigger button. */
  children: React.ReactNode;
  align?: "start" | "end";
}

/** The machine action menu as a dropdown. */
export function MachineActionMenu({ machine, onAction, children, align = "end", unavailable }: MachineActionMenuProps): React.ReactElement {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>{children}</DropdownMenuTrigger>
      <DropdownMenuContent align={align} aria-label={`Actions for ${machine.hostname}`} className="w-[260px]">
        <MachineMenuItems machine={machine} onAction={onAction} unavailable={unavailable} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function MachineMenuItems({
  machine,
  onAction,
  unavailable,
}: {
  machine: MachineMenuTarget;
  onAction: (a: MachineAction) => void;
  unavailable?: Partial<Record<MachineAction, string>>;
}): React.ReactElement {
  return (
    <>
      {groups(machine).map((g, gi) => (
        <React.Fragment key={gi}>
          {gi > 0 && <DropdownMenuSeparator />}
          {g.map((e) => {
            const reason = unavailable?.[e.action] ?? e.blocked?.(machine) ?? null;
            return (
              <DropdownMenuItem
                key={e.action}
                // Unavailable items stay in the tab order so the reason can be read.
                disabled={false}
                aria-disabled={reason ? true : undefined}
                data-danger={e.danger ? "" : undefined}
                title={reason ?? undefined}
                onSelect={(ev) => {
                  if (reason) {
                    ev.preventDefault();
                    return;
                  }
                  onAction(e.action);
                }}
                className={cn(reason && "cursor-not-allowed text-ink-faint [&_svg]:text-ink-faint")}
              >
                <e.Icon />
                {e.label}
                {reason ? <span className="sr-only">, unavailable: {reason}</span> : null}
                {e.shortcut && !reason && <MenuShortcut>{e.shortcut}</MenuShortcut>}
              </DropdownMenuItem>
            );
          })}
        </React.Fragment>
      ))}
    </>
  );
}

/** Static rendering of the same menu, for the design-system page. */
export function MachineMenuStatic({ machine, onAction }: { machine: MachineMenuTarget; onAction?: (a: MachineAction) => void }): React.ReactElement {
  return (
    <div role="menu" aria-label="Machine actions" className="w-[260px] rounded-lg border border-line-2 bg-bg-1 p-1 shadow-pop">
      {groups(machine).map((g, gi) => (
        <React.Fragment key={gi}>
          {gi > 0 && <div role="separator" className="-mx-1 my-1 h-px bg-line" />}
          {g.map((e) => {
            const reason = e.blocked?.(machine) ?? null;
            return (
              <button
                key={e.action}
                type="button"
                role="menuitem"
                aria-disabled={reason ? true : undefined}
                title={reason ?? undefined}
                onClick={() => !reason && onAction?.(e.action)}
                className={cn(
                  "flex h-8 w-full cursor-pointer items-center gap-2 rounded-md px-2 text-left text-[13px] hover:bg-bg-2 [&_svg]:size-4 [&_svg]:text-ink-mute",
                  e.danger && "text-err [&_svg]:text-err",
                  reason && "cursor-not-allowed text-ink-faint hover:bg-transparent [&_svg]:text-ink-faint",
                )}
              >
                <e.Icon />
                {e.label}
                {reason && <span className="sr-only">, unavailable: {reason}</span>}
                {e.shortcut && !reason && <MenuShortcut>{e.shortcut}</MenuShortcut>}
              </button>
            );
          })}
        </React.Fragment>
      ))}
    </div>
  );
}
