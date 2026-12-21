"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";

import { Button } from "@/components/ui/button";
import { CodeBlock } from "@/components/ui/code-block";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";

/** The lab's guided walkthrough, as a side panel. */
export function GuidePanel({ labId, running }: { labId: number; running: boolean }): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["guide", labId], queryFn: () => api.labGuide(labId), retry: 0 });
  const g = q.data?.guide ?? null;
  const [current, setCurrent] = React.useState(0);
  const [hint, setHint] = React.useState(false);
  const mark = useMutation<unknown, ApiError, { id: string; done: boolean }>({
    mutationFn: ({ id, done }) => api.markGuideStep(labId, id, done),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["guide", labId] }),
    onError: (e) => notify.error("Could not save progress", { description: e.detail }),
  });
  const [outputs, setOutputs] = React.useState<Record<string, { exit_code: number; output: string }>>({});
  const ran = useMutation<{ exit_code: number; output: string }, ApiError, { host: string; command: string }>({
    mutationFn: ({ host, command }) => api.runOnNode(labId, host, command),
    onSuccess: (r, v) => setOutputs((o) => ({ ...o, [v.command]: r })),
    onError: (e) => notify.error("Could not run the command", { description: e.detail }),
  });
  React.useEffect(() => setHint(false), [current]);
  if (q.isLoading) return <p className="p-4 text-sm text-ink-dim">Loading the guide…</p>;
  if (q.isError) return <p role="alert" className="p-4 text-sm text-err-fg">Could not load the guide.</p>;
  if (!g) return <p className="p-4 text-sm text-ink-dim">This lab has no guide. Templates that come with a walkthrough add one when the lab is built.</p>;
  const step = g.steps[Math.min(current, g.steps.length - 1)];
  if (!step) return <p className="p-4 text-sm text-ink-dim">This guide has no steps.</p>;
  const doneCount = g.done.length;
  const isDone = g.done.includes(step.id);
  return (
    <aside aria-label="Guide" className="grid content-start gap-3 p-4">
      <div>
        <h2 className="text-base font-semibold text-ink">{g.title}</h2>
        <p className="text-xs text-ink-mute">Step {Math.min(current, g.steps.length - 1) + 1} of {g.steps.length} · {doneCount} done</p>
        <div role="progressbar" aria-valuemin={0} aria-valuemax={g.steps.length} aria-valuenow={doneCount} aria-label="Guide progress" className="mt-1.5 h-1.5 overflow-hidden rounded bg-bg-3">
          <div className="h-full bg-ok" style={{ width: `${(100 * doneCount) / g.steps.length}%` }} />
        </div>
      </div>
      <ol className="grid gap-1">
        {g.steps.map((s, i) => (
          <li key={s.id}>
            <button type="button" aria-current={i === current} onClick={() => setCurrent(i)} className="flex w-full cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-left text-sm text-ink-dim outline-none hover:bg-bg-2 focus-visible:ring-2 focus-visible:ring-info aria-[current=true]:text-ink">
              {g.done.includes(s.id) ? <Check aria-label="Done" className="size-3.5 text-ok-fg" /> : <span aria-hidden="true" className="size-3.5" />}
              {s.title}
            </button>
          </li>
        ))}
      </ol>
      <div className="grid gap-2 rounded-md border border-line bg-bg-1 p-3">
        <h3 className="text-sm font-semibold text-ink">{step.title}</h3>
        {step.body && <p className="whitespace-pre-wrap text-sm text-ink-dim">{step.body}</p>}
        {step.commands.map((c, i) => (
          <div key={i} className="grid gap-1">
            <CodeBlock text={c.command} />
            {c.host && (
              <Button size="sm" variant="secondary" disabled={!running} loading={ran.isPending && ran.variables?.command === c.command} onClick={() => ran.mutate({ host: c.host, command: c.command })}>
                Run on {c.host}
              </Button>
            )}
            {outputs[c.command] && <CodeBlock text={`${outputs[c.command]?.output.trim() || "(no output)"}\n[exit code ${outputs[c.command]?.exit_code}]`} />}
          </div>
        ))}
        {step.hint && (
          <div>
            <button type="button" aria-expanded={hint} onClick={() => setHint((h) => !h)} className="cursor-pointer text-xs text-info-fg underline outline-none focus-visible:ring-2 focus-visible:ring-info">
              {hint ? "Hide hint" : "Show hint"}
            </button>
            {hint && <p className="mt-1 text-sm text-ink-dim">{step.hint}</p>}
          </div>
        )}
      </div>
      <div className="flex gap-2">
        <Button variant="secondary" loading={mark.isPending} onClick={() => mark.mutate({ id: step.id, done: !isDone })}>
          {isDone ? "Mark not done" : "Mark done"}
        </Button>
        <Button disabled={current >= g.steps.length - 1} onClick={() => setCurrent((c) => c + 1)}>
          Next
        </Button>
      </div>
    </aside>
  );
}
