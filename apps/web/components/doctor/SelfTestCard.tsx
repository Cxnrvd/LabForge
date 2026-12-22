"use client";

/** System check: one click builds a tiny lab, runs an atomic test on it and destroys it again. */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Circle, Loader2, MinusCircle, Play, XCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type SelfTestStep } from "@/lib/api/client";

function Mark({ s }: { s: SelfTestStep["status"] }): React.ReactElement {
  if (s === "ok") return <CheckCircle2 className="h-4 w-4 text-ok-fg" aria-hidden="true" />;
  if (s === "fail") return <XCircle className="h-4 w-4 text-err-fg" aria-hidden="true" />;
  if (s === "skipped") return <MinusCircle className="h-4 w-4 text-ink-mute" aria-hidden="true" />;
  return <Circle className="h-4 w-4 text-ink-mute" aria-hidden="true" />;
}

export function SelfTestCard(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["selftest"],
    queryFn: api.selftest,
    retry: 0,
    refetchInterval: (query) => (query.state.data?.running ? 2_000 : false),
  });
  const start = useMutation<unknown, ApiError>({
    mutationFn: api.startSelftest,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["selftest"] }),
    onError: (e) => void notify.error("Could not start the self-test", { description: e.detail }),
  });
  const d = q.data;
  const running = !!d?.running;
  const activeIndex = d ? d.steps.findIndex((s) => s.status === "pending") : -1;
  return (
    <section aria-labelledby="dr-selftest" className="mb-5 rounded-xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <div className="mr-2">
          <h2 id="dr-selftest" className="text-sm font-semibold">Self-test</h2>
          <p className="text-xs text-muted-foreground">Builds a one-machine lab, runs an atomic test on it and destroys it. Takes a few minutes.</p>
        </div>
        <Button className="ml-auto" onClick={() => start.mutate()} disabled={running || start.isPending}>
          {running ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Play className="h-4 w-4" aria-hidden="true" />}
          {running ? "Running" : d?.finished ? "Run again" : "Run self-test"}
        </Button>
      </div>
      {d && d.steps.length > 0 && (
        <>
          <ol className="mt-3 list-none space-y-1 p-0" aria-live="polite">
            {d.steps.map((s, i) => (
              <li key={s.id} className="flex flex-wrap items-center gap-2 text-sm">
                {running && i === activeIndex ? <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden="true" /> : <Mark s={s.status} />}
                <span>{s.title}</span>
                {s.seconds != null && <span className="text-xs text-muted-foreground">{s.seconds} s</span>}
                {s.detail && <span className={s.status === "fail" ? "text-xs text-err-fg" : "text-xs text-muted-foreground"}>{s.detail}</span>}
              </li>
            ))}
          </ol>
          {!running && d.ok !== null && (
            <p role="status" className={d.ok ? "mt-3 text-sm font-medium text-ok-fg" : "mt-3 text-sm font-medium text-err-fg"}>
              {d.ok ? "Pass. This computer can build, run and destroy a lab." : "Fail. See the step marked with a cross."}
            </p>
          )}
        </>
      )}
    </section>
  );
}
