"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { Check, CircleAlert } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { notify } from "@/components/ui/toaster";
import { api, type ScenarioGrade, type ScenarioRun } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";
import { errDetail } from "./setup";

/** The questions, answered and marked. Right answers go green; the hint shows under a wrong one. */
export function Answers({ labId, run }: { labId: number; run: ScenarioRun }): React.ReactElement {
  const [answers, setAnswers] = React.useState<Record<string, string>>({});
  const [result, setResult] = React.useState<ScenarioGrade | null>(null);
  const check = useMutation({
    mutationFn: () => api.gradeScenario(labId, answers),
    onSuccess: setResult,
    onError: (e) => notify.error("Could not check the answers", { description: errDetail(e) }),
  });
  if (run.questions.length === 0) return <p className="text-[13px] text-ink-mute">This scenario has no questions.</p>;
  const rows = new Map(result?.questions.map((q) => [q.id, q]));
  const total = run.questions.reduce((a, q) => a + q.points, 0);
  return (
    <section className="rounded-xl border border-line bg-elev p-4" aria-labelledby="ans-h">
      <div className="mb-3 flex items-center gap-3">
        <h3 id="ans-h" className="text-sm font-semibold">
          Answers
        </h3>
        {result && (
          <span className="ml-auto inline-flex h-6 items-center rounded-full bg-info-t px-2.5 text-xs font-medium text-info-fg">
            {result.score} / {result.total} points
          </span>
        )}
      </div>
      <ol className="m-0 list-none space-y-3 p-0">
        {run.questions.map((q, i) => {
          const row = rows.get(q.id);
          const graded = !!row && row.given.trim() !== "";
          return (
            <li key={q.id} className={cn("rounded-lg border border-l-[3px] bg-bg-1 p-3", graded ? (row.correct ? "border-l-ok border-line" : "border-l-err border-line") : "border-line")}>
              <div className="flex items-start gap-2">
                {graded ? row.correct ? <Check aria-hidden="true" className="mt-0.5 size-4 text-ok" /> : <CircleAlert aria-hidden="true" className="mt-0.5 size-4 text-err" /> : <span className="w-4 text-xs text-ink-mute">{i + 1}</span>}
                <label htmlFor={`q-${q.id}`} className="flex-1 text-[13px] font-medium">
                  {q.text}
                </label>
                <span className="inline-flex h-5 shrink-0 items-center rounded bg-bg-2 px-1.5 font-mono text-[11px] text-ink-mute">{q.points} pts</span>
              </div>
              <Input id={`q-${q.id}`} className="mt-2 font-mono" value={answers[q.id] ?? ""} onChange={(e) => setAnswers((a) => ({ ...a, [q.id]: e.target.value }))} />
              {graded && (
                <p className={cn("mt-2 text-xs", row.correct ? "text-ok-fg" : "text-err-fg")}>
                  {row.correct ? "Correct." : `Not quite.${row.hint ? ` ${row.hint}` : ""}`}
                </p>
              )}
            </li>
          );
        })}
      </ol>
      <div className="mt-4 flex items-center gap-3">
        <Button loading={check.isPending} loadingLabel="Checking" onClick={() => check.mutate()}>
          Check answers
        </Button>
        <span className="text-xs text-ink-mute">{total} points in all. Checking again updates the marks.</span>
      </div>
    </section>
  );
}
