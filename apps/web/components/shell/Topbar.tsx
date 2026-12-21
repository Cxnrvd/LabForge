"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CircleHelp, Keyboard, Menu, Moon, Search, Sun } from "lucide-react";

import { Avatar } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Kbd } from "@/components/ui/kbd";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { SaveStateChip } from "@/components/dashboard/SaveStateChip";
import { hub } from "@/lib/api/hub";
import { cn } from "@/lib/utils/cn";

export interface TopbarProps {
  crumbs: string[];
  isDark: boolean;
  onToggleTheme: () => void;
  onOpenPalette: () => void;
  onOpenHelp: () => void;
  onOpenMenu: () => void;
  paletteCombo: string;
  profileName: string;
  initials: string;
  workspaceName: string;
}

/** 48 px top bar: breadcrumbs on the left; save state, search, help, notifications, theme and account on the right. */
export function Topbar(p: TopbarProps): React.ReactElement {
  const last = p.crumbs.length - 1;
  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-4 px-4">
      <div className="flex min-w-0 items-center gap-2">
        <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu" onClick={p.onOpenMenu}>
          <Menu aria-hidden="true" />
        </Button>
        <nav aria-label="Breadcrumb" className="flex min-w-0 items-center whitespace-nowrap gap-1.5 text-[13px]">
          <Link href="/" className="text-ink-mute no-underline hover:text-ink max-sm:hidden">
            LabForge
          </Link>
          {p.crumbs.map((c, i) => (
            <span key={`${c}-${i}`} className={cn("min-w-0 items-center gap-1.5", i === last ? "flex" : "hidden sm:flex")}>
              <span aria-hidden="true" className={cn("text-ink-faint", i === last && "max-sm:hidden")}>
                /
              </span>
              {i === last ? (
                <span aria-current="page" className="truncate font-medium text-ink">
                  {c}
                </span>
              ) : (
                <span className="truncate text-ink-mute">{c}</span>
              )}
            </span>
          ))}
        </nav>
      </div>

      <div className="flex items-center gap-1.5">
        <SaveStateChip />
        <Button variant="secondary" size="sm" onClick={p.onOpenPalette} aria-label={`Search or jump to (${p.paletteCombo})`}>
          <Search aria-hidden="true" />
          <Kbd className="hidden sm:inline-block">{p.paletteCombo}</Kbd>
        </Button>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Help">
              <CircleHelp aria-hidden="true" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-60">
            <DropdownMenuItem onSelect={p.onOpenHelp}>
              <Keyboard aria-hidden="true" />
              Keyboard shortcuts
              <span className="ml-auto font-mono text-[11px] text-ink-mute">?</span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>

        <NotificationsBell />

        <Button
          variant="ghost"
          size="icon"
          onClick={p.onToggleTheme}
          aria-pressed={!p.isDark}
          aria-label={`Switch to ${p.isDark ? "light" : "dark"} theme`}
        >
          {p.isDark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
        </Button>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Account menu">
              <Avatar initials={p.initials} />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-60">
            <div className="px-2 py-2">
              <b className="text-xs">{p.profileName || "Your profile"}</b>
              <div className="text-[11px] text-ink-mute">{p.workspaceName || "No workspace name yet"}</div>
            </div>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link href="/settings#profile">Your profile</Link>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}

/** The bell: events LabForge raised for the in-app channel. Empty when nothing has happened. */
function NotificationsBell(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications"], queryFn: hub.notifications, refetchInterval: 30_000, retry: 0 });
  const read = useMutation({ mutationFn: hub.markRead, onSuccess: () => void qc.invalidateQueries({ queryKey: ["notifications"] }) });
  const items = q.data?.items ?? [];
  const unread = q.data?.unread ?? 0;
  return (
    <Popover onOpenChange={(o) => o && unread > 0 && read.mutate()}>
      <PopoverTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={unread > 0 ? `Notifications, ${unread} unread` : "Notifications"} className="relative">
          <Bell aria-hidden="true" />
          {unread > 0 && <span aria-hidden="true" className="absolute right-1.5 top-1.5 size-2 rounded-full bg-err" />}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="end" className="w-[380px] border-line-2 bg-bg-1 p-0">
        <div className="flex items-center px-3 py-2.5">
          <b className="flex-1 text-[13px]">Notifications</b>
          <Link href="/settings/notifications" className="text-xs text-ink-dim hover:text-ink">Settings</Link>
        </div>
        {items.length === 0 ? (
          <div className="border-t border-line px-3 py-8 text-center">
            <div className="text-[13px] font-medium">{q.isError ? "Could not load notifications" : "You're all caught up"}</div>
            <p className="mt-1 text-xs text-ink-mute">Finished builds, failures and machines going down show up here.</p>
          </div>
        ) : (
          <ul className="max-h-[360px] list-none overflow-auto border-t border-line p-0">
            {items.slice(0, 20).map((n) => (
              <li key={n.id} className="border-b border-line last:border-b-0">
                <Link href={n.link || "#"} className="block px-3 py-2 hover:bg-bg-2">
                  <span className="text-[13px] font-medium">{n.title}</span>
                  {n.detail && <span className="block text-xs text-ink-mute">{n.detail}</span>}
                  <span className="block text-[11px] text-ink-mute">{new Date(n.at).toLocaleString()}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  );
}
