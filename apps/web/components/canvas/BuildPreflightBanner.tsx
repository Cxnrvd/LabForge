"use client";

import * as React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils/cn";
import { api } from "@/lib/api/client";
import { providerProblem } from "@/lib/preflight";
import { useTopologyStore } from "@/lib/store/topology-store";

/**
 * Surfaces the result of `GET /labs/build/preflight` above the canvas
 * Toolbar so the tester knows before clicking Build whether the API
 * host can actually execute it.
 *
 * Render contract:
 *   - vagrant missing  → red banner, blocks confidence in Build
 *   - warnings and FYIs (extension packs, default-provider mismatch) wait for the Launch step
 *   - all green        → renders nothing (zero visual cost)
 */
export function BuildPreflightBanner(): React.ReactElement | null {
  const topologyProvider = useTopologyStore((s) => s.meta.provider);

  const preflightQ = useQuery({
    queryKey: ["build-preflight", topologyProvider],
    queryFn: () => api.buildPreflight(topologyProvider),
    // Cheap probe; re-poll on a coarse interval so installing Vagrant
    // mid-session clears the banner without a manual refresh.
    refetchInterval: 15_000,
    staleTime: 10_000,
  });

  if (preflightQ.isLoading || !preflightQ.data) return null;

  const problem = providerProblem(preflightQ.data, topologyProvider, { atLaunch: false });
  if (!problem) return null;
  return <PreflightBar tone={problem.tone} message={problem.message} onRecheck={() => preflightQ.refetch()} busy={preflightQ.isFetching} />;
}

function PreflightBar({
  tone,
  message,
  onRecheck,
  busy,
}: {
  tone: "destructive" | "warning";
  message: string;
  onRecheck: () => void;
  busy: boolean;
}): React.ReactElement {
  return (
    <div
      className={cn(
        // z-30: above NodePalette/AttackPathOverlay (z-20), below the
        // Toolbar (z-40). Banner must be visible whenever vagrant is missing.
        "pointer-events-auto absolute left-1/2 top-[76px] z-30 -translate-x-1/2",
        "flex w-[min(680px,calc(100%-9rem))] items-center gap-2 rounded-md border px-3 py-1.5 text-xs shadow-sm",
        tone === "destructive"
          ? "border-red-500/50 bg-red-500/10 text-red-800 dark:text-red-200"
          : "border-amber-500/50 bg-amber-500/10 text-amber-800 dark:text-amber-200",
      )}
      role="status"
    >
      <AlertTriangle
        className={cn(
          "h-3.5 w-3.5 shrink-0",
          tone === "destructive" ? "text-red-600" : "text-amber-600",
        )}
        aria-hidden
      />
      <span className="leading-snug">{message}</span>
      <Button
        variant="ghost"
        size="sm"
        className="ml-auto h-6 px-2 text-[11px]"
        onClick={onRecheck}
        disabled={busy}
      >
        <RefreshCw
          className={cn(
            "mr-1 h-3 w-3",
            busy && "animate-spin",
          )}
        />
        Re-check
      </Button>
    </div>
  );

}
