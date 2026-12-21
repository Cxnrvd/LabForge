"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type ChaosPlan, type ChaosStepInput } from "@/lib/api/client";
import { axis, bar, clock, lanes, parseOffset } from "@/lib/chaos-plan";
import { cn } from "@/lib/utils/cn";

const UNDO = [
  { label: "1 minute", value: 60 },
  { label: "5 minutes", value: 300 },
  { label: "15 minutes", value: 900 },
];
const select = "h-9 rounded-md border border-line bg-bg-1 px-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-info";

const STATE_CLASS: Record<string, string> = {
  waiting: "bg-info-t border-info",
  done: "bg-warn-t border-warn",
  failed: "bg-err-t border-err",
  skipped: "bg-bg-3 border-line opacity-60",
};
const STATE_TEXT: Record<string, string> = { waiting: "waiting", done: "started", failed: "failed", skipped: "skipped" };

function AddStepDialog({ labId, hosts, open, onClose, onAdd }: { labId: number; hosts: string[]; open: boolean; onClose: () => void; onAdd: (s: ChaosStepInput) => void }): React.ReactElement {
  const kinds = useQuery({ queryKey: ["lab-faults", labId], queryFn: () => api.labFaults(labId), enabled: open, retry: 0 });
  const [host, setHost] = React.useState("");
  const [kindId, setKindId] = React.useState("");
  const [value, setValue] = React.useState("");
  const [at, setAt] = React.useState("0");
  const [undo, setUndo] = React.useState(300);
  const list = kinds.data?.kinds ?? [];
  const kind = list.find((k) => k.id === kindId) ?? list[0];
  // Reset only when the dialog opens. `hosts` is a new array every render, so it must not be a dependency.
  const firstHost = hosts[0] ?? "";
  React.useEffect(() => {
    if (open) {
      setHost(firstHost);
      setKindId("");
      setAt("0");
      setUndo(300);
    }
  }, [open, firstHost]);
  React.useEffect(() => setValue(kind?.default ?? ""), [kind?.id, kind?.default]);
  const offset = parseOffset(at);
  const bad = !host || !kind || offset === null || (!!kind.param && value.trim() === "");
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add fault step</DialogTitle>
          <DialogDescription>The fault is injected this long after you start the plan, and undoes itself after the time you pick.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label htmlFor="cp-host">Machine</Label>
            <select id="cp-host" className={select} value={host} onChange={(e) => setHost(e.target.value)}>
              {hosts.map((h) => <option key={h}>{h}</option>)}
            </select>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="cp-kind">Fault</Label>
            <select id="cp-kind" className={select} value={kind?.id ?? ""} onChange={(e) => setKindId(e.target.value)}>
              {list.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
            </select>
            {kind && <span className="text-xs text-ink-mute">{kind.summary}</span>}
          </div>
          {kind?.param && (
            <div className="grid gap-1.5">
              <Label htmlFor="cp-value">{kind.param_label}</Label>
              <Input id="cp-value" value={value} onChange={(e) => setValue(e.target.value)} />
            </div>
          )}
          <div className="grid gap-1.5">
            <Label htmlFor="cp-at">Starts at (minutes, or mm:ss)</Label>
            <Input id="cp-at" className="w-32" value={at} onChange={(e) => setAt(e.target.value)} aria-invalid={offset === null} />
            {offset === null && <span role="alert" className="text-xs text-err-fg">Use minutes such as 5, or mm:ss such as 5:30.</span>}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="cp-undo">Undo after</Label>
            <select id="cp-undo" className={select} value={undo} onChange={(e) => setUndo(Number(e.target.value))}>
              {UNDO.map((u) => <option key={u.value} value={u.value}>{u.label}</option>)}
            </select>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={bad} onClick={() => { if (kind && offset !== null) { onAdd({ at: offset, host, kind: kind.id, value: kind.param ? value.trim() : null, seconds: undo }); onClose(); } }}>
            Add step
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** A plan of faults on a timeline: add steps, start it, and watch each one start. */
export function ChaosPlanCard({ labId, hosts, running }: { labId: number; hosts: string[]; running: boolean }): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery<ChaosPlan, ApiError>({
    queryKey: ["lab-chaos", labId],
    queryFn: () => api.labChaos(labId),
    retry: 0,
    refetchInterval: (c) => (c.state.data?.run?.state === "running" ? 2000 : false),
  });
  const [adding, setAdding] = React.useState(false);
  const plan = q.data;
  const steps = plan?.steps ?? [];
  const live = plan?.run?.state === "running";
  const onDone = (p: ChaosPlan): void => { qc.setQueryData(["lab-chaos", labId], p); };
  const onError = (title: string) => (e: ApiError): void => void notify.error(title, { description: e.detail });
  const save = useMutation<ChaosPlan, ApiError, ChaosStepInput[]>({ mutationFn: (s) => api.saveChaos(labId, s), onSuccess: onDone, onError: onError("Could not save the plan") });
  const start = useMutation<ChaosPlan, ApiError>({ mutationFn: () => api.startChaos(labId), onSuccess: onDone, onError: onError("Could not start the plan") });
  const stop = useMutation<ChaosPlan, ApiError>({ mutationFn: () => api.stopChaos(labId), onSuccess: onDone, onError: onError("Could not stop the plan") });
  const { length, ticks } = axis(steps);
  const rows = lanes(steps);
  const stateOf = (id: string): string => plan?.run?.steps[id]?.state ?? "waiting";
  const runState = plan?.run?.state;

  return (
    <section className="rounded-xl border border-line bg-elev" aria-label="Chaos plan">
      <header className="flex flex-wrap items-center gap-3 px-4 pt-3">
        <h3 className="text-sm font-semibold">Chaos plan</h3>
        {runState && <span className="text-xs text-ink-mute">{runState === "running" ? "Running" : runState === "finished" ? "Finished" : runState === "stopped" ? "Stopped" : "Interrupted"}</span>}
        <div className="ml-auto flex gap-2">
          <Button size="sm" variant="ghost" disabled={!running || live || steps.length >= 40} onClick={() => setAdding(true)}>
            <Plus aria-hidden="true" /> Add fault step
          </Button>
          {live ? (
            <Button size="sm" variant="outline" loading={stop.isPending} loadingLabel="Stopping" onClick={() => stop.mutate()}>Stop plan</Button>
          ) : (
            <Button size="sm" disabled={!running || steps.length === 0} loading={start.isPending} loadingLabel="Starting" onClick={() => start.mutate()}>Start plan</Button>
          )}
        </div>
      </header>
      <div className="p-4 pt-3">
        {q.isError ? (
          <p role="alert" className="text-[13px] text-err-fg">Could not load the plan.</p>
        ) : steps.length === 0 ? (
          <p className="text-[13px] text-ink-mute">No steps yet. A plan lets you break things on a timeline, for example stop a service at 5 minutes and fill a disk at 10.</p>
        ) : (
          <div className="grid gap-1.5">
            <div className="relative ml-24 h-5 text-[11px] text-ink-mute" aria-hidden="true">
              {ticks.map((t, i) => <span key={t} className={cn("absolute font-mono", i === 0 ? "" : i === ticks.length - 1 ? "-translate-x-full" : "-translate-x-1/2")} style={{ left: `${(t / length) * 100}%` }}>{clock(t)}</span>)}
            </div>
            {rows.map((host) => (
              <div key={host} className="flex items-center gap-2">
                <span className="w-22 shrink-0 truncate font-mono text-xs" style={{ width: "5.5rem" }}>{host}</span>
                <div className="relative h-8 flex-1 rounded-md bg-bg-2">
                  {steps.filter((s) => s.host === host).map((s) => {
                    const b = bar(s, length);
                    const st = stateOf(s.id);
                    const label = `${s.kind.replace(/-/g, " ")}${s.value ? ` ${s.value}` : ""}`;
                    return (
                      <div
                        key={s.id}
                        title={`${label}, ${clock(s.at)}, undoes after ${s.seconds < 60 ? `${s.seconds} s` : `${Math.round(s.seconds / 60)} min`}${plan?.run?.steps[s.id]?.error ? `. ${plan.run.steps[s.id]!.error}` : ""}`}
                        className={cn("group absolute top-1 flex h-6 items-center gap-1 overflow-hidden rounded border px-1.5 text-[11px]", STATE_CLASS[st])}
                        style={{ left: `${b.left}%`, width: `${Math.min(b.width, 100 - b.left)}%` }}
                      >
                        <span className="truncate">{label}</span>
                        <span className="sr-only">{STATE_TEXT[st]}</span>
                        {!live && (
                          <button type="button" aria-label={`Remove ${label} on ${host}`} className="ml-auto hidden shrink-0 rounded outline-none focus-visible:ring-2 focus-visible:ring-info group-hover:block group-focus-within:block" onClick={() => save.mutate(steps.filter((x) => x.id !== s.id).map((x) => ({ at: x.at, host: x.host, kind: x.kind, value: x.value, seconds: x.seconds })))}>
                            <X className="size-3" aria-hidden="true" />
                          </button>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
            {steps.some((s) => plan?.run?.steps[s.id]?.state === "failed") && (
              <ul className="mt-1 space-y-0.5 text-xs text-err-fg">
                {steps.filter((s) => plan?.run?.steps[s.id]?.state === "failed").map((s) => <li key={s.id}>{s.host}: {plan?.run?.steps[s.id]?.error}</li>)}
              </ul>
            )}
            <p className="mt-1 text-xs text-ink-mute">Faults a plan has started undo themselves. Stopping the plan only cancels the steps that have not started yet.</p>
          </div>
        )}
      </div>
      <AddStepDialog labId={labId} hosts={hosts} open={adding} onClose={() => setAdding(false)} onAdd={(s) => save.mutate([...steps.map((x) => ({ at: x.at, host: x.host, kind: x.kind, value: x.value, seconds: x.seconds })), s])} />
    </section>
  );
}
