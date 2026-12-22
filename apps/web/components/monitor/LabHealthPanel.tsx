"use client";

/**
 * Per-container health for a running Docker lab: which machine is ready, still starting or stuck,
 * how long a slow one usually takes, and its last log lines. It sits above the Live view so a lab
 * that says "building" can be told apart from one that is simply waiting on a slow machine.
 */

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Loader2, PauseCircle, XCircle } from "lucide-react";

import { api, type LabHealthService } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

const WATCH = new Set(["building", "partial", "running"]);

function Mark({ status }: { status: LabHealthService["status"] }): React.ReactElement {
  if (status === "ready") return <CheckCircle2 className="h-4 w-4 text-ok-fg" aria-hidden="true" />;
  if (status === "starting") return <Loader2 className="h-4 w-4 animate-spin text-ink-dim motion-reduce:animate-none" aria-hidden="true" />;
  if (status === "slow") return <AlertTriangle className="h-4 w-4 text-warn-fg" aria-hidden="true" />;
  if (status === "paused" || status === "stopped") return <PauseCircle className="h-4 w-4 text-ink-mute" aria-hidden="true" />;
  return <XCircle className="h-4 w-4 text-err-fg" aria-hidden="true" />;
}

const LABEL: Record<LabHealthService["status"], string> = {
  ready: "Ready",
  starting: "Starting",
  slow: "Slower than usual",
  unhealthy: "Unhealthy",
  stopped: "Not running",
  paused: "Paused",
};

function wait(s: LabHealthService): string | null {
  if (s.remaining_min == null || s.usual_min == null) return null;
  if (s.status === "slow") return `Up for ${Math.round(s.elapsed_min ?? 0)} min. Usual: ${s.usual_min[0]} to ${s.usual_min[1]} min`;
  return `About ${Math.max(1, Math.ceil(s.remaining_min))} min left at most. Usual: ${s.usual_min[0]} to ${s.usual_min[1]} min`;
}

export function LabHealthPanel({ labId, labStatus }: { labId: number; labStatus: string | undefined }): React.ReactElement | null {
  const enabled = !!labStatus && WATCH.has(labStatus);
  const q = useQuery({
    queryKey: ["lab-health", labId],
    queryFn: () => api.labHealthDetail(labId),
    enabled,
    retry: 0,
    refetchInterval: 5_000,
  });
  const [open, setOpen] = React.useState<string | null>(null);
  const [showAll, setShowAll] = React.useState(false);
  const data = q.data;
  if (!enabled || !data || data.kind !== "docker" || data.services.length === 0) return null;

  const problems = data.services.filter((s) => s.status !== "ready");
  const shown = showAll ? data.services : problems;
  const total = data.services.length;
  const ready = total - problems.length;

  return (
    <section aria-label="Machine health" className="mx-6 mt-4 rounded-xl border border-line bg-elev p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-sm font-semibold">Machine health</h2>
        <span className="text-xs text-ink-dim" aria-live="polite">
          {ready} of {total} ready{problems.length ? `, ${problems.length} still ${problems.length === 1 ? "needs" : "need"} attention` : ""}
        </span>
        <button
          type="button"
          className="ml-auto text-xs underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2"
          onClick={() => setShowAll((v) => !v)}
          aria-expanded={showAll}
        >
          {showAll ? "Show only machines that need attention" : "Show all machines"}
        </button>
      </div>
      {shown.length === 0 ? (
        <p className="mt-2 text-sm text-ink-dim">Every machine reports healthy.</p>
      ) : (
        <ul className="mt-3 list-none divide-y divide-line p-0">
          {shown.map((s) => {
            const expanded = open === s.service;
            const hasLogs = s.logs.length > 0;
            return (
              <li key={s.service} className="py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Mark status={s.status} />
                  <b className="font-mono text-[13px]">{s.service}</b>
                  <span className={cn("text-xs", s.status === "unhealthy" ? "text-err-fg" : s.status === "slow" ? "text-warn-fg" : "text-ink-dim")}>
                    {LABEL[s.status]}
                  </span>
                  {hasLogs && (
                    <button
                      type="button"
                      className="ml-auto inline-flex items-center gap-1 text-xs underline"
                      aria-expanded={expanded}
                      onClick={() => setOpen(expanded ? null : s.service)}
                    >
                      {expanded ? <ChevronDown className="h-3 w-3" aria-hidden="true" /> : <ChevronRight className="h-3 w-3" aria-hidden="true" />}
                      Last log lines
                    </button>
                  )}
                </div>
                <p className="ml-6 text-xs text-ink-dim">
                  {s.message}
                  {wait(s) ? `. ${wait(s)}` : ""}
                </p>
                {expanded && hasLogs && (
                  <pre className="ml-6 mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-md bg-bg-1 p-2 font-mono text-[11px] text-ink-dim">
                    {s.logs.join("\n")}
                  </pre>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
