"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusBadge } from "@/components/ui/status-badge";
import { Tile } from "@/components/ui/tile";
import { notify } from "@/components/ui/toaster";
import { api, type ScenarioRun } from "@/lib/api/client";
import { clockT, span } from "@/lib/scenario";
import { cn } from "@/lib/utils/cn";
import { errDetail } from "./setup";

const time = (iso: string | null | undefined): string =>
  iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }) : "n/a";

/** The instructor's view of a run: what happened, what the team found, and the seeded values. */
export function Debrief({ labId, run }: { labId: number; run: ScenarioRun }): React.ReactElement {
  const q = useQuery({
    queryKey: ["scenario-debrief-full", labId, run.started_at, run.status],
    queryFn: () => api.scenarioDebrief(labId),
    retry: false,
  });
  const download = async (): Promise<void> => {
    try {
      const md = await api.scenarioDebriefMarkdown(labId);
      const url = URL.createObjectURL(new Blob([md], { type: "text/markdown" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `debrief-lab${labId}.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      notify.error("Could not export the debrief", { description: errDetail(e) });
    }
  };

  if (q.isPending) return <Skeleton className="h-48" />;
  if (q.isError || !q.data) return <Callout tone="bad" title="Could not load the debrief">{errDetail(q.error)}</Callout>;
  const d = q.data;
  const ran = d.timeline.filter((t) => t.status === "ok").length;
  const found = (d.answers ?? []).filter((a) => a.given);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="text-[15px] font-semibold">Debrief</h3>
        <Button className="ml-auto" variant="secondary" onClick={() => void download()}>
          <Download aria-hidden="true" /> Export Markdown
        </Button>
      </div>

      <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(140px,1fr))]">
        <Tile label="Duration" value={d.duration_seconds != null ? span(d.duration_seconds) : run.status === "running" ? "Running" : "n/a"} />
        <Tile label="Steps run" value={`${ran}/${d.timeline.length}`} />
        <Tile label="Score" value={`${d.score ?? 0}/${d.total ?? 0}`} hint={found.length === 0 ? "No answers yet" : undefined} />
        <Tile label="Seed" value={<span className="font-mono">{d.seed}</span>} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <section aria-labelledby="did-h">
          <h4 id="did-h" className="mb-2 text-xs font-semibold text-ink-mute">
            What the attacker did
          </h4>
          <ol className="m-0 list-none space-y-2 p-0">
            {d.timeline.map((t) => (
              <li key={t.index} className="rounded-lg border border-line bg-elev p-3">
                <div className="flex items-start gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="text-[13px] font-medium">{t.name}</div>
                    <div className="font-mono text-[11px] text-ink-mute">
                      {clockT(t.at)} · {t.host ?? "n/a"}
                      {t.technique && ` · ${t.technique}`}
                      {t.started_at && ` · ran ${time(t.started_at)}`}
                    </div>
                  </div>
                  <StatusBadge state={t.status === "ok" ? "succeeded" : t.status === "failed" ? "failed" : t.status === "skipped" ? "stopped" : "queued"} label={t.status === "ok" ? "Done" : t.status === "pending" ? "Not run" : t.status} size="sm" />
                </div>
                {t.detail && <pre className="mt-2 overflow-auto rounded bg-bg-2 p-2 font-mono text-[11px]">{t.detail}</pre>}
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="found-h">
          <h4 id="found-h" className="mb-2 text-xs font-semibold text-ink-mute">
            What the team found
          </h4>
          {found.length === 0 ? (
            <p className="rounded-lg border border-dashed border-line p-4 text-xs text-ink-mute">No answers have been checked yet. Use the Answers tab.</p>
          ) : (
            <ul className="m-0 list-none space-y-2 p-0">
              {found.map((a) => (
                <li key={a.id} className={cn("rounded-lg border border-l-[3px] bg-elev p-3", a.correct ? "border-l-ok border-line" : "border-l-err border-line")}>
                  <div className="text-[13px] font-medium">{a.text}</div>
                  <div className="mt-1 font-mono text-xs">{a.given}</div>
                  <div className="mt-1 text-[11px] text-ink-mute">
                    {a.correct ? "Correct" : "Wrong"} · {a.correct ? a.points : 0} of {a.points} pts · {time(a.at)}
                  </div>
                </li>
              ))}
            </ul>
          )}
          {Object.keys(d.values).length > 0 && (
            <div className="mt-4">
              <h4 className="mb-2 text-xs font-semibold text-ink-mute">Seeded values</h4>
              <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs">
                {Object.entries(d.values).map(([k, v]) => (
                  <React.Fragment key={k}>
                    <dt className="text-ink-mute">{k}</dt>
                    <dd className="m-0 break-all font-mono">{v}</dd>
                  </React.Fragment>
                ))}
              </dl>
            </div>
          )}
        </section>
      </div>

      {d.notes && d.notes.length > 0 && (
        <ul className="m-0 list-none space-y-0.5 p-0 text-xs text-ink-mute">
          {d.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      {d.debrief && <p className="whitespace-pre-line text-[13px] text-ink-dim">{d.debrief}</p>}
    </div>
  );
}
