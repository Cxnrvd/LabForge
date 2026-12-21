"use client";

/**
 * /health-checks: every template is checked each night and the result kept for 14 nights.
 *   GET /api/v1/health-checks, POST /api/v1/health-checks/run, PUT /api/v1/health-checks/schedule
 */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { RunDrawer } from "@/components/health/RunDrawer";
import { ScheduleDialog } from "@/components/health/ScheduleDialog";
import { STATUS_LABEL, span, whenShort } from "@/components/health/format";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { DataTable, Td, Th } from "@/components/ui/table";
import { api, type HealthStatus } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

const TONE = { healthy: "ok", failing: "err", slow: "warn", running: "info" } as const;
const SQ = { healthy: "bg-ok", failing: "bg-err", slow: "bg-warn", running: "bg-info" } as const;
const NIGHTS = 14;

function History({ values }: { values: HealthStatus[] }): React.ReactElement {
  const pad = NIGHTS - values.length;
  return (
    <span className="inline-flex gap-[3px]" role="img" aria-label={`Last ${values.length} nights: ${values.map((v) => STATUS_LABEL[v].toLowerCase()).join(", ") || "none yet"}`}>
      {Array.from({ length: Math.max(0, pad) }).map((_, i) => (
        <span key={`p${i}`} aria-hidden="true" className="size-2.5 rounded-[2px] bg-line" />
      ))}
      {values.map((v, i) => (
        <span key={i} aria-hidden="true" title={`Night ${i + 1}: ${STATUS_LABEL[v]}`} className={cn("size-2.5 rounded-[2px]", SQ[v])} />
      ))}
    </span>
  );
}

export default function HealthChecksPage(): React.ReactElement {
  const qc = useQueryClient();
  const [open, setOpen] = React.useState<number | null>(null);
  const [editing, setEditing] = React.useState(false);
  const q = useQuery({
    queryKey: ["health-checks"],
    queryFn: api.healthChecks,
    retry: 0,
    refetchInterval: (query) => (query.state.data?.batch.running ? 2_000 : 30_000),
  });
  const data = q.data;
  const running = data?.batch.running === true;

  const start = useMutation({
    mutationFn: (templateId?: string) => (templateId ? api.healthRunOne(templateId) : api.healthRunAll()),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["health-checks"] });
      setOpen(null);
    },
    onError: (e: unknown) => toast.error(e instanceof Error ? e.message : "Could not start the check"),
  });
  const save = useMutation({
    mutationFn: (v: { runAt: string; enabled: boolean }) => api.healthSchedule(v.runAt, v.enabled),
    onSuccess: () => {
      setEditing(false);
      void qc.invalidateQueries({ queryKey: ["health-checks"] });
    },
  });

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-5 flex flex-wrap items-start gap-3">
            <div className="mr-2">
              <h1 className="text-lg font-semibold">Health checks</h1>
              <p className="text-xs text-muted-foreground">Every night, LabForge checks that each template can be built.</p>
            </div>
            <Button className="ml-auto" disabled={running || start.isPending || !data} onClick={() => start.mutate(undefined)}>
              {running ? `Running ${data?.batch.done ?? 0} of ${data?.batch.total ?? 0}` : "Run now"}
            </Button>
          </div>

          {q.isError && <Callout tone="bad" title="Could not load the health checks">The API did not answer. Check that it is running.</Callout>}
          {q.isPending && <Skeleton className="h-64 w-full" />}

          {data && (
            <>
              <div className="mb-3 flex flex-wrap items-center gap-2">
                <span className="text-sm">{data.schedule.enabled ? `Every night at ${data.schedule.run_at}` : "Nightly checks are off"}</span>
                <Button variant="ghost" size="sm" onClick={() => setEditing(true)}>Edit</Button>
                <span className="grow" />
                <b className="text-sm">
                  {data.checked === 0 ? "No templates checked yet" : `${data.healthy} of ${data.checked} templates healthy`}
                </b>
              </div>

              {data.templates.length === 0 ? (
                <EmptyState title="No templates" description="There is nothing to check yet." />
              ) : (
                <DataTable aria-label="Health of each template">
                  <thead>
                    <tr>
                      <Th>Template</Th><Th>Status</Th><Th>Last run</Th><Th>Duration</Th><Th>Checks passed</Th><Th>Failure reason</Th><Th>Last 14 nights</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.templates.map((t) => {
                      const r = t.last;
                      const go = (): void => {
                        if (r) setOpen(r.id);
                      };
                      return (
                        <tr
                          key={t.template_id}
                          tabIndex={r ? 0 : undefined}
                          className={r ? "cursor-pointer" : undefined}
                          onClick={go}
                          onKeyDown={(e) => {
                            if (r && (e.key === "Enter" || e.key === " ")) {
                              e.preventDefault();
                              go();
                            }
                          }}
                        >
                          <Td><b>{t.template_name}</b></Td>
                          <Td>{r ? <Chip tone={TONE[r.status]}>{STATUS_LABEL[r.status]}</Chip> : <Chip tone="mute">Not run yet</Chip>}</Td>
                          <Td className="whitespace-nowrap font-mono text-xs">{r ? whenShort(r.started_at) : ""}</Td>
                          <Td className="whitespace-nowrap">{r ? span(r.duration_s) : ""}</Td>
                          <Td className="font-mono text-xs">{r ? `${r.passed}/${r.total}` : ""}</Td>
                          <Td className="max-w-[22rem] text-xs">{r?.reason}</Td>
                          <Td><History values={t.history} /></Td>
                        </tr>
                      );
                    })}
                  </tbody>
                </DataTable>
              )}
              <p className="mt-3 text-xs text-muted-foreground">
                A check validates the template, generates its lab files and confirms its images are on this computer. It does not start any machines.
              </p>
            </>
          )}
        </div>
      </div>
      <RunDrawer runId={open} onClose={() => setOpen(null)} onRunAgain={(id) => start.mutate(id)} busy={running || start.isPending} />
      <ScheduleDialog
        open={editing}
        runAt={data?.schedule.run_at ?? "02:00"}
        enabled={data?.schedule.enabled ?? true}
        saving={save.isPending}
        error={save.isError ? "Could not save the schedule." : null}
        onClose={() => setEditing(false)}
        onSave={(runAt, enabled) => save.mutate({ runAt, enabled })}
      />
    </>
  );
}
