"use client";

import * as React from "react";

import {
  useComboLabel,
  useOpenPaletteRequest,
  useShortcut,
} from "@/lib/shortcuts";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { Icon } from "@/components/dashboard/nav-icons";
import { Sidebar } from "@/components/dashboard/Sidebar";
import { useTheme } from "next-themes";

import { CommandPalette } from "@/components/canvas/CommandPalette";
import { LaunchDialog } from "@/components/launch/LaunchDialog";
import { KeybindingsHelp } from "@/components/dashboard/KeybindingsHelp";
import { SaveStateChip } from "@/components/dashboard/SaveStateChip";
import { api } from "@/lib/api/client";
import { useSettings, useSummary } from "@/lib/api/hooks";
import { useVendorCatalogSync } from "@/lib/icons/use-vendor-catalog";
import { profileInitials } from "@/lib/utils/profile";
import { setWorkspaceDefaults } from "@/lib/settings/defaults";
import { useTopologyStore } from "@/lib/store/topology-store";
import { cn } from "@/lib/utils/cn";

/**
 * LabForge Dashboard 10 application shell.
 *
 * Renders the 220 px sidebar + the topmost ``.tb1`` breadcrumb. Per-page
 * ``tb2`` (tabs) and ``tb3`` (actions) toolbars are rendered by each page
 * via the `<PageToolbars>` helper exported from this module — kept here so
 * every page imports a single, consistent component family.
 *
 * Every visual rule in this shell comes from labforge-designs.html / the
 * ``.lf .…`` classes in apps/web/styles/labforge-d10.css. The shadcn HSL
 * palette stays available for the existing leaf components (drawers,
 * tooltips, sonner toasts), but the page chrome is purely D10-classed.
 */

/* ============================================================
   Shell
   ============================================================ */

export function AppShell({
  children,
}: {
  children: React.ReactNode;
}): React.ReactElement {
  const pathname = usePathname() ?? "/";
  const [paletteOpen, setPaletteOpen] = React.useState(false);
  const [helpOpen, setHelpOpen] = React.useState(false);
  const [drawerOpen, setDrawerOpen] = React.useState(false);
  const { theme, resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  // SSR-safe: render dark tokens until hydration so the data-theme attribute
  // matches the server output, then flip to the user's actual preference.
  const activeTheme = mounted ? (resolvedTheme ?? theme ?? "dark") : "dark";
  const isDark = activeTheme !== "light";
  const toggleTheme = (): void => setTheme(isDark ? "light" : "dark");

  useShortcut("palette", () => setPaletteOpen((v) => !v));
  useShortcut("help", () => setHelpOpen(true));
  useOpenPaletteRequest(() => setPaletteOpen(true));
  const paletteCombo = useComboLabel("palette");

  // Live counts feeding badges in the sidebar + tb1. Cheap polls; failures
  // are silent so the shell renders even if the API is down.
  const labsQ = useQuery<Array<{ id: number; name?: string; status: string }>>({
    queryKey: ["labs"],
    queryFn: () => fetch("/api/v1/labs").then((r) => r.json()),
    refetchInterval: 8000,
    staleTime: 4000,
  });
  const healthQ = useQuery<{ status?: string }>({
    queryKey: ["api-health"],
    queryFn: () => fetch("/api/v1/health").then((r) => r.json()),
    refetchInterval: 15_000,
    staleTime: 8_000,
  });
  const apiOk = healthQ.data?.status === "ok";
  useVendorCatalogSync();
  const summaryQ = useSummary();
  const settingsQ = useSettings();
  const counts = summaryQ.data;
  // Hand the saved defaults to the canvas store, which is created before they load.
  React.useEffect(() => {
    if (!settingsQ.data) return;
    setWorkspaceDefaults(settingsQ.data);
    useTopologyStore.getState().refreshDefaultCreds();
  }, [settingsQ.data]);
  const labsCount = counts?.labs_total ?? labsQ.data?.length ?? 0;
  const profileName = settingsQ.data?.profile_name.trim() ?? "";
  const initials = profileInitials(
    profileName,
    settingsQ.data?.profile_initials,
  );
  const workspaceName = settingsQ.data?.workspace_name ?? "";
  const runningLabs = (labsQ.data ?? []).filter(
    (l) => l.status === "running" || l.status === "partial",
  );
  const runningCount = runningLabs.length;
  const activeLab = runningLabs[0]
    ? {
        id: runningLabs[0].id,
        name: runningLabs[0].name ?? `Lab ${runningLabs[0].id}`,
        status: runningLabs[0].status,
      }
    : null;

  const heartbeatQ = useQuery({
    queryKey: ["sidebar-heartbeat", activeLab?.id],
    queryFn: () => api.getLabHeartbeat(activeLab!.id),
    enabled: activeLab !== null,
    refetchInterval: 10_000,
    staleTime: 5_000,
  });
  const vms = heartbeatQ.data?.vms ?? [];
  const labNodes =
    vms.length > 0
      ? {
          up: vms.filter((v) => v.state === "running").length,
          total: vms.length,
        }
      : null;

  const breadcrumb = breadcrumbFor(pathname);

  // Pages that own multi-pane internal scrolling — disable the outer
  // `.content` scroll so only the individual panes scroll their own
  // content. Each of these pages already wires per-pane `overflow-y: auto`.
  const noOuterScroll =
    pathname === "/cves" ||
    pathname === "/vendors" ||
    pathname === "/labs" ||
    pathname.startsWith("/labs/") ||
    pathname === "/build" ||
    pathname === "/build/validate";

  return (
    <div
      className="lf"
      data-theme={isDark ? "dark" : "light"}
      suppressHydrationWarning
    >
      <div className="frame">
        <Sidebar
          pathname={pathname}
          open={drawerOpen}
          onOpenChange={setDrawerOpen}
          counts={{
            labs: labsCount,
            templates: counts?.templates,
            vendors: counts?.vendors,
            images: counts?.images_total,
          }}
          runningCount={runningCount}
          activeLab={activeLab}
          labNodes={labNodes}
          profileName={profileName}
          initials={initials}
          workspaceName={workspaceName}
          apiOk={apiOk}
          isDark={isDark}
          onToggleTheme={toggleTheme}
          onOpenPalette={() => setPaletteOpen(true)}
          paletteCombo={paletteCombo}
        />

        <div className="frame-main">
          <header className="tb1">
            <button
              type="button"
              className="burger"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open menu"
            >
              <Icon name="menu" size={20} />
            </button>
            <div className="crumb">
              <span style={{ marginLeft: 0 }}>LabForge</span>
              {breadcrumb.map((seg, i) => (
                <React.Fragment key={i}>
                  <span style={{ color: "var(--d10-fg-faint)", marginLeft: 8 }}>
                    /
                  </span>
                  <span
                    className={i === breadcrumb.length - 1 ? "head" : undefined}
                  >
                    {seg}
                  </span>
                </React.Fragment>
              ))}
            </div>
            <div className="right">
              <SaveStateChip />
              {runningCount > 0 && (
                <Link
                  href="/monitor"
                  className="running-chip"
                  aria-label={`${runningCount} running, open Monitor`}
                >
                  <span className="dot" />
                  {runningCount} running
                </Link>
              )}
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                className="kbd"
                style={{ cursor: "pointer" }}
                aria-label={`Open command palette (${paletteCombo})`}
              >
                {paletteCombo}
              </button>
              <button
                type="button"
                className="iconbtn"
                onClick={() => setHelpOpen(true)}
                aria-label="Help (?)"
              >
                <Icon name="help" />
              </button>
              <span className="iconbtn bell" title={`${runningCount} running`}>
                <Icon name="bell" />
                {runningCount > 0 && <span className="n">{runningCount}</span>}
              </span>
              <Link
                href="/settings#profile"
                className="avtar"
                aria-label="Profile settings"
                title={profileName || "Profile"}
              >
                {initials}
              </Link>
            </div>
          </header>

          <main
            className={cn("content", noOuterScroll && "content--noscroll")}
            style={{
              flex: 1,
              minHeight: 0,
              display: "flex",
              flexDirection: "column",
            }}
          >
            {children}
          </main>
        </div>
      </div>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <LaunchDialog />
      <KeybindingsHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}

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

/* ============================================================
   Internal helpers
   ============================================================ */

function breadcrumbFor(pathname: string): string[] {
  if (pathname === "/") return ["Workspace", "Home"];
  const segments = pathname.split("/").filter(Boolean);
  const head = segments[0] ?? "";
  switch (head) {
    case "build":
      if (segments[1] === "validate") return ["Build", "Validation"];
      if (segments[1] === "generate") return ["Build", "Launch"];
      return ["Canvas"];
    case "labs":
      return segments.length > 1
        ? ["Workspace", "Labs", segments[1] ?? ""]
        : ["Workspace", "Labs"];
    case "monitor":
      return segments.length > 1
        ? ["Workspace", "Monitor", segments[1] ?? ""]
        : ["Workspace", "Monitor"];
    case "templates":
      return ["Catalog", "Templates"];
    case "vendors":
      return ["Catalog", "Vendors"];
    case "images":
      return ["Catalog", "Images"];
    case "cves":
      return ["Catalog", "CVEs"];
    case "wifi-lab":
      return ["Workspace", "WiFi Lab"];
    case "webinar":
      return ["Workspace", "WiFi Lab", "Run sheet"];
    case "settings":
      return ["System", "Settings"];
    case "doctor":
      return ["System", "System check"];
    case "onboard":
      return ["System", "Setup guide"];
    case "design-system":
      return ["System", "Design system"];
    case "states":
      return ["System", "Empty & error states"];
    case "learn":
      return ["Workspace", "Learn"];
    default:
      return [head.charAt(0).toUpperCase() + head.slice(1)];
  }
}
