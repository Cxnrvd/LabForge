"use client";

import * as React from "react";
import Link from "next/link";
import { MoreHorizontal, Pause, Play, Square } from "lucide-react";

import { MonitorHeader } from "@/components/patterns/monitor";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { StatusBadge } from "@/components/ui/status-badge";
import { builtAgo } from "@/lib/live";
import { cn } from "@/lib/utils/cn";

export interface HeaderTab {
  id: string;
  label: string;
}

/** Lab name, state, provider, network and time on the left; the lab's actions on the right; then the tab bar. */
export function LabHeader({
  name,
  status,
  provider,
  network,
  built,
  live,
  tabs,
  view,
  onView,
  canResume,
  resumeLabel,
  canPause,
  canStop,
  stopLabel,
  busy,
  onResume,
  onPause,
  onStop,
  onReload,
  onShell,
  shellLabel,
  onGolden,
  onReviewEdits,
  onDestroy,
  onSnapshot,
  onRestoreSnapshot,
  guideOpen,
  onGuide,
  editHref,
}: {
  name: string;
  status: string | undefined;
  provider: string | undefined;
  network?: string;
  built: string;
  live: boolean;
  tabs: readonly HeaderTab[];
  view: string;
  onView: (id: string) => void;
  canResume: boolean;
  resumeLabel: string;
  canPause: boolean;
  canStop: boolean;
  stopLabel: string;
  busy: boolean;
  onResume: () => void;
  onPause: () => void;
  onStop: () => void;
  onReload: () => void;
  onShell: () => void;
  shellLabel: string;
  onGolden?: () => void;
  onReviewEdits?: () => void;
  onDestroy: () => void;
  onSnapshot?: () => void;
  onRestoreSnapshot?: () => void;
  guideOpen?: boolean;
  onGuide?: () => void;
  editHref: string;
}): React.ReactElement {
  return (
    <>
      <MonitorHeader>
        <h1 className="text-lg font-semibold">{name}</h1>
        {status && <StatusBadge state={status} />}
        {provider && <span className="inline-flex h-5 items-center rounded border border-line px-1.5 text-[11px] text-ink-dim">{provider === "virtualbox" ? "VirtualBox" : provider === "vmware" ? "VMware" : provider === "docker" ? "Docker" : provider}</span>}
        {network && <span className="font-mono text-xs text-ink-mute">{network}</span>}
        {built && <span className="text-xs text-ink-mute">{built}</span>}
        <span
          className={cn("inline-flex h-5 items-center gap-1 rounded-full border px-2 text-[11px]", live ? "border-ok/50 text-ok-fg" : "border-warn/50 text-warn-fg")}
          title={live ? "Updates arrive as they happen" : "The live feed is not connected; the page asks again every few seconds"}
        >
          {live ? "Live" : "Feed offline"}
        </span>
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button asChild variant="secondary">
            <Link href={editHref}>Edit lab</Link>
          </Button>
          {onGuide && (
            <Button variant="secondary" aria-pressed={guideOpen} onClick={onGuide}>
              Guide
            </Button>
          )}
          {onSnapshot && (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="secondary">Snapshot</Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={onSnapshot}>Take snapshot…</DropdownMenuItem>
                <DropdownMenuItem onSelect={onRestoreSnapshot}>Restore snapshot…</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )}
          {canResume && (
            <Button loading={busy} loadingLabel="Starting" onClick={onResume}>
              <Play aria-hidden="true" /> {resumeLabel}
            </Button>
          )}
          {canPause && (
            <Button variant="secondary" disabled={busy} onClick={onPause}>
              <Pause aria-hidden="true" /> Pause
            </Button>
          )}
          {canStop && (
            <Button variant="secondary" disabled={busy} onClick={onStop}>
              <Square aria-hidden="true" /> {stopLabel}
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="secondary" size="icon" aria-label="More lab actions">
                <MoreHorizontal aria-hidden="true" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onSelect={onShell}>{shellLabel}</DropdownMenuItem>
              <DropdownMenuItem onSelect={onReload}>Reload</DropdownMenuItem>
              {onGolden && <DropdownMenuItem onSelect={onGolden}>Save Windows disk</DropdownMenuItem>}
              {onReviewEdits && <DropdownMenuItem onSelect={onReviewEdits}>Review canvas changes…</DropdownMenuItem>}
              <DropdownMenuSeparator />
              <DropdownMenuItem data-danger="" onSelect={onDestroy}>
                Destroy lab
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </MonitorHeader>
      <nav aria-label="Monitor view" className="flex gap-5 overflow-x-auto border-b border-line px-6">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-current={view === t.id ? "page" : undefined}
            onClick={() => onView(t.id)}
            className={cn(
              "-mb-px h-10 shrink-0 cursor-pointer border-b-2 text-[13px] hover:text-ink",
              view === t.id ? "border-ink font-medium text-ink" : "border-transparent text-ink-mute",
            )}
          >
            {t.label}
          </button>
        ))}
      </nav>
    </>
  );
}
