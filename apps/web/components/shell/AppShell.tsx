"use client";

import * as React from "react";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useTheme } from "next-themes";

import { CommandPalette } from "@/components/canvas/CommandPalette";
import { KeybindingsHelp } from "@/components/dashboard/KeybindingsHelp";
import { LaunchDialog } from "@/components/launch/LaunchDialog";
import { breadcrumbFor } from "@/components/shell/breadcrumbs";
import { SidebarContent } from "@/components/shell/Sidebar";
import { Topbar } from "@/components/shell/Topbar";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { api } from "@/lib/api/client";
import { useSettings, useSummary } from "@/lib/api/hooks";
import { useVendorCatalogSync } from "@/lib/icons/use-vendor-catalog";
import { useComboLabel, useOpenPaletteRequest, useShortcut } from "@/lib/shortcuts";
import { setWorkspaceDefaults } from "@/lib/settings/defaults";
import { useTopologyStore } from "@/lib/store/topology-store";
import { cn } from "@/lib/utils/cn";
import { profileInitials } from "@/lib/utils/profile";

/**
 * Application shell: a 256 px sidebar (56 px rail when collapsed) and the
 * main column, inside the framed layout from the designs. Below 768 px the
 * sidebar becomes a drawer.
 */
export function AppShell({ children }: { children: React.ReactNode }): React.ReactElement {
  const pathname = usePathname() ?? "/";
  const [paletteOpen, setPaletteOpen] = React.useState(false);
  const [helpOpen, setHelpOpen] = React.useState(false);
  const [drawerOpen, setDrawerOpen] = React.useState(false);
  const [rail, setRail] = React.useState(false);
  const { theme, resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  // Each page gets its own tab title, so screen reader users hear where they are on navigation.
  React.useEffect(() => {
    const crumbs = breadcrumbFor(pathname);
    const page = crumbs[crumbs.length - 1];
    document.title = page ? `${page} · LabForge` : "LabForge — Mission Control";
  }, [pathname]);
  React.useEffect(() => {
    setMounted(true);
    try {
      setRail(window.localStorage.getItem("lf-rail") === "1");
    } catch {
      /* ignore */
    }
  }, []);
  const toggleRail = (): void =>
    setRail((r) => {
      try {
        window.localStorage.setItem("lf-rail", r ? "0" : "1");
      } catch {
        /* ignore */
      }
      return !r;
    });

  // Render dark tokens until hydration so the server and client markup match.
  const activeTheme = mounted ? (resolvedTheme ?? theme ?? "dark") : "dark";
  const isDark = activeTheme !== "light";
  const toggleTheme = (): void => setTheme(isDark ? "light" : "dark");

  useShortcut("palette", () => setPaletteOpen((v) => !v));
  useShortcut("help", () => setHelpOpen(true));
  useOpenPaletteRequest(() => setPaletteOpen(true));
  const paletteCombo = useComboLabel("palette");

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

  const profileName = settingsQ.data?.profile_name.trim() ?? "";
  const initials = profileInitials(profileName, settingsQ.data?.profile_initials);
  const workspaceName = settingsQ.data?.workspace_name ?? "";
  const runningLabs = (labsQ.data ?? []).filter((l) => l.status === "running" || l.status === "partial");
  const first = runningLabs[0];

  const heartbeatQ = useQuery({
    queryKey: ["sidebar-heartbeat", first?.id],
    queryFn: () => api.getLabHeartbeat(first!.id),
    enabled: first !== undefined,
    refetchInterval: 10_000,
    staleTime: 5_000,
  });
  const vms = heartbeatQ.data?.vms ?? [];
  const activeLab = first
    ? {
        id: first.id,
        name: first.name ?? `Lab ${first.id}`,
        up: vms.length > 0 ? vms.filter((v) => v.state === "running").length : undefined,
        total: vms.length > 0 ? vms.length : undefined,
      }
    : null;

  // Pages that own multi-pane scrolling turn off the outer scroll.
  const noOuterScroll =
    pathname === "/cves" ||
    pathname === "/vendors" ||
    pathname === "/labs" ||
    pathname.startsWith("/labs/") ||
    pathname === "/build" ||
    pathname === "/build/validate";

  const sidebarProps = {
    pathname,
    counts: { templates: counts?.templates, vendors: counts?.vendors, images: counts?.images_total },
    activeLab,
    profileName,
    initials,
    workspaceName,
    apiOk,
    paletteCombo,
    onOpenPalette: () => setPaletteOpen(true),
  };

  // The first-run window is shown on its own, outside the shell.
  if (pathname === "/first-run") {
    return (
      <div className="min-h-screen bg-page text-ink" data-theme={isDark ? "dark" : "light"} suppressHydrationWarning>
        {children}
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-page text-ink" data-theme={isDark ? "dark" : "light"} suppressHydrationWarning>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-primary-ink"
      >
        Skip to content
      </a>
      <div
        className={cn(
          "grid h-screen overflow-hidden bg-frame transition-[grid-template-columns] duration-150 md:m-6 md:h-[calc(100vh-48px)] md:rounded-[28px]",
          rail ? "md:grid-cols-[56px_minmax(0,1fr)]" : "md:grid-cols-[256px_minmax(0,1fr)]",
          "grid-cols-[minmax(0,1fr)]",
        )}
      >
        <aside className="hidden min-h-0 overflow-hidden md:block" aria-label="Sidebar">
          <SidebarContent {...sidebarProps} rail={rail} onToggleRail={toggleRail} />
        </aside>

        <div className="flex h-full min-h-0 min-w-0 flex-col">
          <Topbar
            crumbs={breadcrumbFor(pathname)}
            isDark={isDark}
            onToggleTheme={toggleTheme}
            onOpenPalette={() => setPaletteOpen(true)}
            onOpenHelp={() => setHelpOpen(true)}
            onOpenMenu={() => setDrawerOpen(true)}
            paletteCombo={paletteCombo}
            profileName={profileName}
            initials={initials}
            workspaceName={workspaceName}
          />
          {/* `lf lf-embed` keeps the pages that are not rebuilt yet styled until their batch lands. */}
          <div className="lf lf-embed" data-theme={isDark ? "dark" : "light"} suppressHydrationWarning>
            <main
              id="main"
              tabIndex={-1}
              className={cn("content", noOuterScroll && "content--noscroll")}
              style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}
            >
              {children}
            </main>
          </div>
        </div>
      </div>

      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
        <SheetContent side="left" className="w-[280px] gap-0 p-0">
          <SheetTitle className="sr-only">Main navigation</SheetTitle>
          <SidebarContent {...sidebarProps} rail={false} inDrawer onNavigate={() => setDrawerOpen(false)} />
        </SheetContent>
      </Sheet>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
      <LaunchDialog />
      <KeybindingsHelp open={helpOpen} onOpenChange={setHelpOpen} />
    </div>
  );
}
