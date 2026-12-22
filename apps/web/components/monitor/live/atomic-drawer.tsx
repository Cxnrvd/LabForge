"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { CodeBlock } from "@/components/ui/code-block";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetBody, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { SwitchRow } from "@/components/ui/switch";
import { api, type ApiError, type AtomicRun, type AtomicTest } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

type View = "tests" | "history";

function ago(started: number, now: number): string {
  const s = Math.max(0, Math.round(now / 1000 - started));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  return `${Math.floor(s / 3600)} h ago`;
}

/** The detection line for a finished run. Colour is never the only signal: each state has words. */
export function DetectionLine({ run }: { run: AtomicRun }): React.ReactElement {
  const d = run.detection;
  if (d.state === "detected") {
    const top = d.alerts[0];
    return (
      <p className="text-sm font-medium text-ok-fg">
        Detected by Wazuh rule {top?.rule_id}
        {top?.description ? `: ${top.description}` : ""}
      </p>
    );
  }
  if (d.state === "not-detected") {
    return (
      <div>
        <p className="text-sm font-medium text-err-fg">
          Not detected{d.other_alerts ? `. Wazuh raised ${d.other_alerts} other alert${d.other_alerts === 1 ? "" : "s"} on this machine, none for ${run.technique}` : ""}
        </p>
        {d.why && <p className="mt-1 text-[13px] text-ink-dim">Why: {d.why.message}</p>}
      </div>
    );
  }
  if (d.state === "no-source") return <p className="text-sm text-ink-dim">This lab has no Wazuh manager, so detection cannot be checked.</p>;
  return <p className="text-sm text-ink-dim">Waiting for Wazuh. Alerts can take up to a minute.</p>;
}

/** Search the Atomic tests that fit this machine, run one, and see whether it was detected. */
export function AtomicDrawer({
  labId,
  hostname,
  platform,
  onClose,
}: {
  labId: number;
  hostname: string | null;
  platform: "linux" | "windows" | "other";
  onClose: () => void;
}): React.ReactElement {
  const qc = useQueryClient();
  const [view, setView] = React.useState<View>("tests");
  const [search, setSearch] = React.useState("");
  const [picked, setPicked] = React.useState<AtomicTest | null>(null);
  const [inputs, setInputs] = React.useState<Record<string, string>>({});
  const [cleanup, setCleanup] = React.useState(true);
  const [last, setLast] = React.useState<AtomicRun | null>(null);
  const [now, setNow] = React.useState(() => Date.now());
  React.useEffect(() => {
    setView("tests");
    setSearch("");
    setPicked(null);
    setLast(null);
  }, [hostname]);
  React.useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 5000);
    return () => window.clearInterval(t);
  }, []);

  const fits = platform === "linux";
  const catalog = useQuery({
    queryKey: ["atomic-catalog", platform, search],
    queryFn: () => api.atomicCatalog(platform === "other" ? "linux" : platform, search),
    enabled: !!hostname && fits,
    retry: 0,
  });
  const hist = useQuery<{ runs: AtomicRun[] }, ApiError>({
    queryKey: ["atomic-history", labId, hostname],
    queryFn: () => api.atomicHistory(labId, hostname ?? ""),
    enabled: !!hostname,
    refetchInterval: (q) => (q.state.data?.runs.some((r) => r.detection.state === "waiting") ? 8000 : false),
    retry: 0,
  });
  const run = useMutation<AtomicRun, ApiError, void>({
    mutationFn: () => api.runAtomic(labId, hostname ?? "", { test_id: picked?.id ?? "", inputs, cleanup }),
    onSuccess: (r) => {
      setLast(r);
      void qc.invalidateQueries({ queryKey: ["atomic-history", labId, hostname] });
    },
  });
  const current = last ? ((hist.data?.runs ?? []).find((r) => r.id === last.id) ?? last) : null;

  const pick = (t: AtomicTest): void => {
    setPicked(t);
    setInputs(Object.fromEntries(t.inputs.map((i) => [i.name, i.default])));
    setLast(null);
    run.reset();
  };
  const preview = picked ? previewCommand(picked.command, inputs, picked) : "";

  return (
    <Sheet open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <SheetContent wide aria-describedby={undefined}>
        <SheetHeader>
          <SheetTitle>Run an Atomic test on {hostname}</SheetTitle>
          <SheetDescription>Small attacker actions, so you can check your detection. Run them only on lab machines.</SheetDescription>
        </SheetHeader>
        <div role="tablist" aria-label="Atomic test views" className="flex gap-4 border-b border-line">
          {(["tests", "history"] as const).map((v) => (
            <button
              key={v}
              role="tab"
              aria-selected={view === v}
              onClick={() => setView(v)}
              className={cn("-mb-px border-b-2 px-1 pb-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-info", view === v ? "border-ink text-ink" : "border-transparent text-ink-dim hover:text-ink")}
            >
              {v === "tests" ? "Tests" : "History"}
            </button>
          ))}
        </div>
        <SheetBody>
          {view === "history" ? (
            <HistoryList runs={hist.data?.runs ?? []} loading={hist.isLoading} error={hist.isError ? hist.error.detail : null} now={now} />
          ) : !fits ? (
            <Callout tone="warn" title="This machine is not a Linux machine">
              Only Linux tests can run for now. Windows tests need a Windows machine and are not built yet.
            </Callout>
          ) : (
            <div className="grid gap-4 md:grid-cols-[240px_minmax(0,1fr)]">
              <div className="grid content-start gap-2">
                <Input aria-label="Search tests" placeholder="Technique id or name" value={search} onChange={(e) => setSearch(e.target.value)} />
                {catalog.isLoading ? (
                  <p className="text-sm text-ink-dim">Loading tests…</p>
                ) : catalog.isError ? (
                  <p role="alert" className="text-sm text-err-fg">Could not load the tests.</p>
                ) : (catalog.data?.tests ?? []).length === 0 ? (
                  <p className="text-sm text-ink-dim">No test matches. Add more folders with LABFORGE_ATOMIC_DIRS.</p>
                ) : (
                  <ul className="grid gap-1">
                    {catalog.data?.tests.map((t) => (
                      <li key={t.id}>
                        <button
                          onClick={() => pick(t)}
                          aria-pressed={picked?.id === t.id}
                          className={cn("w-full rounded-md border px-2.5 py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-info", picked?.id === t.id ? "border-info bg-info-t" : "border-line bg-bg-1 hover:bg-bg-2")}
                        >
                          <span className="block font-mono text-[11px] text-ink-mute">{t.technique}</span>
                          <span className="block text-sm text-ink">{t.name}</span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              <div className="grid min-w-0 content-start gap-3">
                {!picked ? (
                  <p className="text-sm text-ink-dim">Pick a test to see what it does.</p>
                ) : (
                  <>
                    <div>
                      <p className="text-xs text-ink-mute">{picked.technique} · {picked.technique_name}</p>
                      <h3 className="text-base font-semibold text-ink">{picked.name}</h3>
                      {picked.description && <p className="mt-1 text-sm text-ink-dim">{picked.description}</p>}
                    </div>
                    {picked.inputs.length > 0 && (
                      <div className="grid gap-2">
                        {picked.inputs.map((i) => (
                          <div key={i.name} className="grid gap-1">
                            <Label htmlFor={`atomic-${i.name}`}>{i.description || i.name}</Label>
                            <Input id={`atomic-${i.name}`} className="font-mono" value={inputs[i.name] ?? ""} onChange={(e) => setInputs((v) => ({ ...v, [i.name]: e.target.value }))} />
                          </div>
                        ))}
                      </div>
                    )}
                    <div className="grid gap-1">
                      <p className="text-xs font-medium text-ink-mute">Command{picked.elevation ? " (runs as root)" : ""}</p>
                      <CodeBlock text={preview} />
                    </div>
                    {picked.cleanup && (
                      <>
                        <div className="grid gap-1">
                          <p className="text-xs font-medium text-ink-mute">Cleanup command</p>
                          <CodeBlock text={previewCommand(picked.cleanup, inputs, picked)} />
                        </div>
                        <SwitchRow label="Run cleanup after" hint="Undoes what the test changed." checked={cleanup} onCheckedChange={setCleanup} />
                      </>
                    )}
                    {run.isError && <p role="alert" className="text-sm text-err-fg">{run.error.detail}</p>}
                    {current && (
                      <div className="grid gap-2 rounded-md border border-line bg-bg-1 p-3">
                        <DetectionLine run={current} />
                        <p className="text-xs text-ink-mute">
                          Exit code {current.exit_code}
                          {current.cleaned_up === true ? ". Cleaned up." : current.cleaned_up === false ? ". Cleanup failed." : ""}
                        </p>
                        {current.output.trim() && <CodeBlock text={current.output} />}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          )}
        </SheetBody>
        <SheetFooter>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
          {view === "tests" && fits && (
            <Button disabled={!picked} loading={run.isPending} loadingLabel="Running" onClick={() => run.mutate()}>
              Run test
            </Button>
          )}
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}

function previewCommand(text: string, values: Record<string, string>, test: AtomicTest): string {
  return text.replace(/#\{([A-Za-z0-9_]+)\}/g, (m, name: string) => values[name] ?? test.inputs.find((i) => i.name === name)?.default ?? m).trim();
}

function HistoryList({ runs, loading, error, now }: { runs: AtomicRun[]; loading: boolean; error: string | null; now: number }): React.ReactElement {
  if (loading) return <p className="text-sm text-ink-dim">Loading history…</p>;
  if (error) return <p role="alert" className="text-sm text-err-fg">{error}</p>;
  if (runs.length === 0) return <p className="text-sm text-ink-dim">No tests have run on this machine yet.</p>;
  return (
    <ul className="grid gap-2">
      {runs.map((r) => (
        <li key={r.id} className="grid gap-1 rounded-md border border-line bg-bg-1 p-3">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-sm text-ink">
              <span className="font-mono text-xs text-ink-mute">{r.technique}</span> {r.name}
            </span>
            <span className="shrink-0 text-xs text-ink-mute">{ago(r.started, now)}</span>
          </div>
          <DetectionLine run={r} />
        </li>
      ))}
    </ul>
  );
}
