"use client";

import * as React from "react";
import Link from "next/link";

import { cn } from "@/lib/utils/cn";

/* ============================================================
   Per-page toolbars
   ============================================================ */

export interface TabSpec {
  id: string;
  label: string;
  count?: number | string;
  countTone?: "ok" | "warn" | "err" | "accent";
  onSelect?: () => void;
  active?: boolean;
  href?: string;
}

export interface PageToolbarsProps {
  tabs?: TabSpec[];
  /** Optional right-aligned hint inside tb2 (e.g. "⌥+1…9 to switch"). */
  tabHint?: React.ReactNode;
  /** Whole tb3 content. Pages compose buttons + dividers themselves so
   *  the shell stays generic across canvas/templates/labs/etc. */
  actions?: React.ReactNode;
  /** Drop tb2 entirely (e.g. dashboard page). */
  noTabs?: boolean;
  /** Drop tb3 entirely (rare; dashboard does this). */
  noActions?: boolean;
}

/**
 * Render the second + third toolbar rows. Pages opt-in:
 *
 *   <PageToolbars
 *     tabs={[{ id: "all", label: "All labs", count: 7, active: true }]}
 *     actions={<><input className="search" placeholder="Search…" />…</>}
 *   />
 */
export function PageToolbars({
  tabs,
  tabHint,
  actions,
  noTabs,
  noActions,
}: PageToolbarsProps): React.ReactElement {
  return (
    <>
      {!noTabs && (
        <div className="tb2">
          {tabs?.map((t) =>
            t.href ? (
              <Link
                key={t.id}
                href={t.href}
                className={cn("tab", t.active && "act")}
                style={{ textDecoration: "none" }}
              >
                {t.label}
                {t.count !== undefined && (
                  <span className={cn("ct", t.countTone)}>· {t.count}</span>
                )}
              </Link>
            ) : (
              <button
                key={t.id}
                type="button"
                className={cn("tab", t.active && "act")}
                onClick={t.onSelect}
              >
                {t.label}
                {t.count !== undefined && (
                  <span className={cn("ct", t.countTone)}>· {t.count}</span>
                )}
              </button>
            ),
          )}
          {tabHint && <span className="right">{tabHint}</span>}
        </div>
      )}
      {!noActions && actions !== undefined && (
        <div className="tb3">{actions}</div>
      )}
    </>
  );
}

