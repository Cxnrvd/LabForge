"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, PanelLeftClose, PanelLeftOpen, Search, Wrench } from "lucide-react";

import { Avatar } from "@/components/ui/avatar";
import { Dot } from "@/components/ui/dot";
import { Kbd } from "@/components/ui/kbd";
import { isActive, NAV, type NavItem } from "@/components/shell/nav";
import { cn } from "@/lib/utils/cn";

export interface SidebarProps {
  pathname: string;
  counts: { templates?: number; vendors?: number; images?: number };
  /** The running lab, if any, with how many of its machines are up. */
  activeLab: { id: number; name: string; up?: number; total?: number } | null;
  profileName: string;
  initials: string;
  workspaceName: string;
  apiOk: boolean;
  paletteCombo: string;
  onOpenPalette: () => void;
  /** Rail mode shows icons only. */
  rail: boolean;
  onToggleRail?: () => void;
  /** Used inside the mobile drawer: always full width, no rail toggle. */
  inDrawer?: boolean;
  onNavigate?: () => void;
  onOpenAccount?: () => void;
}

const ITEM =
  "relative flex h-[38px] items-center gap-3 rounded-[10px] px-3 text-[13.5px] font-medium text-ink-dim no-underline hover:bg-bg-2 hover:text-ink";

function Item({ item, active, rail, count, onNavigate }: { item: NavItem; active: boolean; rail: boolean; count?: number; onNavigate?: () => void }) {
  const inner = (
    <>
      <item.Icon aria-hidden="true" className="size-[18px] shrink-0" />
      <span className={cn("min-w-0 flex-1 truncate", rail && "sr-only")}>{item.label}</span>
      {!rail && count !== undefined && (
        <span className="ml-auto rounded-full border border-line bg-bg-2 px-1.5 text-[11px] font-medium leading-4 text-ink-mute">{count}</span>
      )}
      {!rail && item.soon && <span className="ml-auto text-[11px] text-ink-mute">Soon</span>}
    </>
  );
  const cls = cn(
    ITEM,
    rail && "justify-center px-0",
    active &&
      "bg-[color-mix(in_srgb,var(--ink)_9%,transparent)] text-ink shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--ink)_10%,transparent)] before:absolute before:-left-3 before:bottom-[9px] before:top-[9px] before:w-1 before:rounded-r before:bg-ink before:content-['']",
  );
  if (item.soon) {
    return (
      <span
        role="link"
        aria-disabled="true"
        title={`${item.label}: not available yet`}
        className={cn(cls, "cursor-not-allowed text-ink-faint hover:bg-transparent hover:text-ink-faint")}
      >
        {inner}
      </span>
    );
  }
  return (
    <Link href={item.href} title={item.label} aria-current={active ? "page" : undefined} onClick={onNavigate} className={cls}>
      {inner}
    </Link>
  );
}

export function SidebarContent(p: SidebarProps): React.ReactElement {
  const { rail } = p;
  const [collapsed, setCollapsed] = React.useState<Record<string, boolean>>({});
  React.useEffect(() => {
    try {
      const raw = window.localStorage.getItem("lf-nav-collapsed");
      if (raw) setCollapsed(JSON.parse(raw) as Record<string, boolean>);
    } catch {
      /* ignore unreadable saved state */
    }
  }, []);
  const toggleGroup = (id: string): void =>
    setCollapsed((c) => {
      const next = { ...c, [id]: !c[id] };
      try {
        window.localStorage.setItem("lf-nav-collapsed", JSON.stringify(next));
      } catch {
        /* storage full or blocked */
      }
      return next;
    });

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className={cn("flex items-center gap-2.5 px-3 pb-2 pt-3", rail && "flex-col px-0")}>
        <span className="grid size-[30px] shrink-0 place-items-center rounded-[9px] bg-ink text-bg">
          <Wrench aria-hidden="true" className="size-4" />
        </span>
        {!rail && (
          <div className="min-w-0 flex-1 leading-tight">
            <b className="block text-sm font-semibold">LabForge</b>
            <span className="text-[11px] text-ink-mute">cyber range builder</span>
          </div>
        )}
        {!p.inDrawer && p.onToggleRail && (
          <button
            type="button"
            onClick={p.onToggleRail}
            aria-label={rail ? "Expand sidebar" : "Collapse sidebar"}
            className="grid size-7 shrink-0 cursor-pointer place-items-center rounded-md text-ink-mute hover:bg-bg-2 hover:text-ink"
          >
            {rail ? <PanelLeftOpen aria-hidden="true" className="size-4" /> : <PanelLeftClose aria-hidden="true" className="size-4" />}
          </button>
        )}
      </div>

      <button
        type="button"
        onClick={() => {
          p.onNavigate?.();
          p.onOpenPalette();
        }}
        aria-label="Search or jump to"
        className={cn(
          "mx-3 my-1 flex h-[38px] cursor-pointer items-center gap-2 rounded-[10px] border border-line bg-bg-1 px-2 text-left text-ink-mute hover:border-line-2",
          rail && "mx-2 w-[calc(100%-16px)] justify-center px-0",
        )}
      >
        <Search aria-hidden="true" className="size-4 shrink-0" />
        {!rail && (
          <>
            <span className="flex-1 text-[13px]">Search or jump to</span>
            <Kbd>{p.paletteCombo}</Kbd>
          </>
        )}
      </button>

      <nav aria-label="Main navigation" className="min-h-0 flex-1 overflow-auto px-3 pb-2">
        {NAV.map((g) => {
          const isCollapsed = !rail && collapsed[g.id];
          return (
            <div key={g.id}>
              {rail ? (
                <div aria-hidden="true" className="mx-auto mb-0.5 mt-2 h-px w-4 bg-line" />
              ) : (
                <button
                  type="button"
                  aria-expanded={!isCollapsed}
                  onClick={() => toggleGroup(g.id)}
                  className="flex w-full cursor-pointer items-center justify-between px-2 pb-1 pt-3 text-[10.5px] font-semibold uppercase tracking-[.09em] text-ink-mute"
                >
                  <span>{g.label}</span>
                  <ChevronDown aria-hidden="true" className={cn("size-3.5 transition-transform duration-100", isCollapsed && "-rotate-90")} />
                </button>
              )}
              {!isCollapsed && (
                <div className="flex flex-col gap-0.5">
                  {g.items.map((item) => (
                    <Item
                      key={item.href}
                      item={item}
                      rail={rail}
                      active={isActive(p.pathname, item)}
                      count={item.count ? p.counts[item.count] : undefined}
                      onNavigate={p.onNavigate}
                    />
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </nav>

      <div className={cn("flex flex-col gap-3 border-t border-line p-3", rail && "items-center px-2")}>
        {p.activeLab && (
          <Link
            href={`/monitor/${p.activeLab.id}`}
            onClick={p.onNavigate}
            className={cn(
              "flex items-start gap-2 rounded-xl border border-line bg-bg px-2.5 py-2 text-ink no-underline hover:border-line-2",
              rail && "p-2",
            )}
            title={`${p.activeLab.name} is running`}
          >
            <Dot kind="pulse" className="mt-[5px] text-ok" />
            {!rail && (
              <div className="min-w-0">
                <b className="block truncate text-xs font-semibold">{p.activeLab.name}</b>
                <span className="text-[11px] text-ink-mute">
                  {p.activeLab.up !== undefined && p.activeLab.total !== undefined
                    ? `${p.activeLab.up} of ${p.activeLab.total} machines up`
                    : "Running"}
                </span>
              </div>
            )}
            {rail && <span className="sr-only">{p.activeLab.name} is running</span>}
          </Link>
        )}
        <Link
          href="/settings#profile"
          onClick={p.onNavigate}
          aria-label="Profile settings"
          className="flex w-full items-center gap-2 rounded-md text-left text-ink no-underline"
        >
          <Avatar initials={p.initials} />
          {!rail && (
            <span className="min-w-0 flex-1 leading-tight">
              <b className="block truncate text-xs font-semibold">{p.profileName || "Your profile"}</b>
              <span className="block truncate text-[11px] text-ink-mute">{p.workspaceName || "No workspace name yet"}</span>
            </span>
          )}
          <Dot kind="solid" className={p.apiOk ? "text-ok" : "text-err"} title={p.apiOk ? "API online" : "API not answering"} />
        </Link>
      </div>
    </div>
  );
}
