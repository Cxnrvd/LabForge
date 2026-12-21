"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { Chip } from "@/components/ui/chip";
import { cn } from "@/lib/utils/cn";

interface Item {
  label: string;
  href?: string;
  /** Needs user accounts or a hosted service, so there is nothing to open. */
  notBuilt?: boolean;
}

const ITEMS: Item[] = [
  { label: "General", href: "/settings" },
  { label: "Providers", href: "/settings/providers" },
  { label: "Sources", href: "/settings/sources" },
  { label: "API", href: "/settings/api" },
  { label: "Storage", href: "/settings/storage" },
  { label: "Downloads and mirror", href: "/settings/mirror" },
  { label: "Limits", href: "/settings/limits" },
  { label: "Users and roles", notBuilt: true },
  { label: "Security", notBuilt: true },
  { label: "Notifications", href: "/settings/notifications" },
];

const ROW = "flex h-[34px] items-center gap-2 whitespace-nowrap rounded-md px-2.5 text-[13px]";

/** The settings list on the left (a scrolling row on a narrow screen). */
export function SettingsNav(): React.ReactElement {
  const path = usePathname();
  return (
    <nav aria-label="Settings" className="flex shrink-0 gap-0.5 overflow-x-auto pb-1 lg:w-[200px] lg:flex-col lg:overflow-visible lg:pb-0">
      {ITEMS.map((it) =>
        it.href ? (
          <Link
            key={it.label}
            href={it.href}
            aria-current={path === it.href ? "page" : undefined}
            className={cn(ROW, "text-ink-dim hover:bg-bg-2 hover:text-ink aria-[current=page]:bg-bg-3 aria-[current=page]:font-medium aria-[current=page]:text-ink")}
          >
            {it.label}
          </Link>
        ) : (
          <span key={it.label} className={cn(ROW, "text-ink-mute")}>
            {it.label}
            <Chip tone="mute">Not built</Chip>
          </span>
        ),
      )}
    </nav>
  );
}
