"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleAlert, Circle, Loader2, Pause, Play, SkipForward, Square } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Progress } from "@/components/ui/progress";
import { StatusBadge } from "@/components/ui/status-badge";
import { notify } from "@/components/ui/toaster";
import { api, type ScenarioRun, type ScenarioStepStatus } from "@/lib/api/client";
import { STEP_WORD, clockT, countdown, currentStep, elapsed, stepsDone } from "@/lib/scenario";
import { cn } from "@/lib/utils/cn";
import { errDetail } from "./setup";

const STEP_BADGE: Record<ScenarioStepStatus, string> = { pending: "queued", running: "building", ok: "succeeded", failed: "failed", skipped: "stopped" };

function StepIcon({ status }: { status: ScenarioStepStatus }): React.ReactElement {
  const cls = "size-5 shrink-0";
  if (status === "ok") return <Check aria-hidden="true" className={cn(cls, "text-ok")} />;
  if (status === "failed") return <CircleAlert aria-hidden="true" className={cn(cls, "text-err")} />;
  if (status === "running") return <Loader2 aria-hidden="true" className={cn(cls, "animate-spin text-ok")} />;
  return <Circle aria-hidden="true" className={cn(cls, "text-ink-faint")} />;
}

/** The run as it happens: progress, each step, and the controls. */
export function RunView({ labId, run }: { labId: number; run: ScenarioRun }): React.ReactElement {
  const qc = useQueryClient();
  const [now, setNow] = React.useState(() => Date.now());
  const live = run.status === "running" || run.status === "paused";
  React.useEffect(() => {
    if (!live) return;
    const t = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(t);
  }, [live]);

  // What each step does (the instructor's view of the command), shown under the step.
  const key = useQuery({
    queryKey: ["scenario-debrief", labId, run.started_at],
    queryFn: () => api.scenarioDebrief(labId),
    staleTime: Infinity,
    retry: false,
  });
  const detail = new Map((key.data?.timeline ?? []).map((t) => [t.index, t]));

  const act = useMutation({
    mutationFn: (a: "pause" | "resume" | "skip" | "retry" | "stop") => (a === "stop" ? api.stopScenario(labId) : api.controlScenario(labId, a)),
    onSuccess: (r) => qc.setQueryData(["scenario-state", labId], { run: r }),
    onError: (e) => notify.error("Could not do that", { description: errDetail(e) }),
  });

  const total = run.steps.length;
  const done = stepsDone(run.results);
  const cur = currentStep(run.results);
  const t = elapsed(run, now);
  const length = run.steps.at(-1)?.at ?? 0;
  const pct = run.status === "done" ? 100 : length > 0 ? Math.min(100, (t / length) * 100) : 0;
  const nextAt = cur >= 0 ? run.steps[cur]?.at : undefined;
  const failedCount = run.results.filter((r) => r.status === "failed").length;
  const heldOnFailure = run.status === "paused" && run.paused_reason === "step_failed";
  const subtitle =
    run.status === "done"
      ? failedCount > 0
        ? `All ${total} steps ran, ${failedCount} failed`
        : `All ${total} steps ran`
      : run.status === "paused"
        ? heldOnFailure
          ? "Held on a failed step"
          : "Paused"
        : run.status === "running" && cur >= 0 && run.results[cur]?.status === "pending" && nextAt !== undefined
          ? `Step ${done + 1} of ${total} · next step ${countdown(nextAt - t)}`
          : `Step ${Math.min(done + 1, total)} of ${total}`;
  const badge = run.status === "paused" ? "paused" : run.status === "interrupted" ? "stopped" : run.status === "done" ? (failedCount > 0 ? "partial" : "succeeded") : run.status === "running" ? "running" : run.status;

  return (
    <div className="space-y-4">
      <section className="rounded-xl border border-line bg-elev p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div className="min-w-0 flex-1 basis-56">
            <h3 className="text-[15px] font-semibold">{run.title}</h3>
            <p className="text-xs text-ink-mute">
              Started {new Date(run.started_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })} · {clockT(t)}
              {run.time_scale !== 1 && ` · speed ${run.time_scale === 0 ? "rehearsal" : `${Math.round(1 / run.time_scale)}×`}`}
              {run.options?.noise && ` · noise ${run.options.noise}`}
            </p>
          </div>
          <StatusBadge state={badge} label={badge === "partial" ? "Finished with failures" : undefined} />
          {live && (
            <>
              {run.status === "paused" ? (
                <Button variant="secondary" loading={act.isPending} onClick={() => act.mutate("resume")}>
                  <Play aria-hidden="true" /> {heldOnFailure ? "Continue" : "Resume"}
                </Button>
              ) : (
                <Button variant="secondary" loading={act.isPending} onClick={() => act.mutate("pause")}>
                  <Pause aria-hidden="true" /> Pause scenario
                </Button>
              )}
              <Button variant="secondary" disabled={act.isPending || heldOnFailure} onClick={() => act.mutate("skip")}>
                <SkipForward aria-hidden="true" /> Skip to next step
              </Button>
              <Button variant="ghost" className="text-err-fg" disabled={act.isPending} onClick={() => act.mutate("stop")}>
                <Square aria-hidden="true" /> Stop
              </Button>
            </>
          )}
        </div>
        <div className="mt-4 flex items-center gap-3">
          <Progress aria-label="Scenario progress" value={pct} className="flex-1" />
          <span className="shrink-0 text-xs text-ink-mute" role="status">
            {subtitle}
          </span>
        </div>
        {run.notes && run.notes.length > 0 && (
          <ul className="m-0 mt-3 list-none space-y-0.5 p-0 text-[11px] text-ink-mute">
            {run.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        )}
      </section>

      {run.error && (
        <Callout tone="bad" title={heldOnFailure ? "A step failed" : "The run stopped"}>
          {run.error}
        </Callout>
      )}

      <ol className="m-0 list-none space-y-3 p-0">
        {run.steps.map((s) => {
          const r = run.results[s.index];
          const status: ScenarioStepStatus = r?.status ?? "pending";
          const info = detail.get(s.index);
          const countdownHere = run.status === "running" && status === "pending" && s.index === cur && nextAt !== undefined;
          return (
            <li
              key={s.index}
              className={cn(
                "rounded-xl border bg-elev p-4",
                status === "running" ? "border-ok" : status === "failed" ? "border-err" : "border-line",
              )}
            >
              <div className="flex items-start gap-3">
                <StepIcon status={status} />
                <div className="min-w-0 flex-1">
                  <div className="text-[13px] font-medium">{s.name}</div>
                  <div className="text-xs text-ink-mute">
                    <span className="font-mono">{clockT(s.at)}</span>
                    {info?.technique && <span> · {info.technique}</span>}
                    {s.host && <span> · {s.host}</span>}
                    {r?.started_at && <span> · ran {new Date(r.started_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })}</span>}
                    {countdownHere && <span> · {countdown((nextAt ?? 0) - t)}</span>}
                  </div>
                </div>
                <StatusBadge state={STEP_BADGE[status]} label={STEP_WORD[status]} size="sm" />
              </div>
              {info?.detail && <pre className="mt-3 overflow-auto rounded-md bg-bg-2 p-2.5 font-mono text-xs">{info.detail}</pre>}
              {r?.error && <p className="mt-2 text-xs text-err-fg">{r.error}</p>}
              {r?.output && (
                <details className="mt-2">
                  <summary className="cursor-pointer text-xs text-info-fg">Show output</summary>
                  <pre className="mt-1 max-h-48 overflow-auto rounded-md bg-bg-2 p-2.5 font-mono text-[11px]">{r.output}</pre>
                </details>
              )}
              {status === "failed" && heldOnFailure && (
                <div className="mt-3 flex gap-2">
                  <Button size="sm" variant="secondary" loading={act.isPending} onClick={() => act.mutate("retry")}>
                    Retry step
                  </Button>
                  <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate("skip")}>
                    Move on
                  </Button>
                </div>
              )}
            </li>
          );
        })}
      </ol>

      {run.injects.length > 0 && (
        <section aria-labelledby="inj-h" className="rounded-xl border border-line bg-elev p-4">
          <h3 id="inj-h" className="mb-2 text-sm font-semibold">
            Injects sent
          </h3>
          <ul className="m-0 list-none space-y-2 p-0">
            {run.injects.map((i, idx) => (
              <li key={idx} className="rounded-md border border-[color-mix(in_srgb,var(--warn)_40%,transparent)] bg-[color-mix(in_srgb,var(--warn)_8%,transparent)] p-2.5 text-xs">
                <span className="mr-2 font-mono text-ink-mute">{new Date(i.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}</span>
                {i.text}
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
