"use client";

/** /detection-coverage: which ATT&CK techniques were tried, and whether the SIEM caught them. */

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { api, type CoverageTechnique } from "@/lib/api/client";
import { TACTICS } from "@/lib/attack";
import { downloadString } from "@/lib/canvas/export";
import { cn } from "@/lib/utils/cn";

const sel = "h-9 rounded-md border border-line bg-bg-1 px-2 text-sm";
const STATUS_LABEL = { detected: "Detected", missed: "Missed", "not-run": "Not run" } as const;
const CELL = {
  detected: "border-ok bg-ok-t text-ink",
  missed: "border-err bg-bg-1 text-ink",
  "not-run": "border-line bg-bg-2 text-ink-mute",
} as const;
const MARK = { detected: "✓", missed: "✗", "not-run": "-" } as const;

export default function DetectionCoveragePage(): React.ReactElement {
  const [lab, setLab] = React.useState(0);
  const [scenario, setScenario] = React.useState("");
  const [tab, setTab] = React.useState<"matrix" | "rules">("matrix");
  const [open, setOpen] = React.useState<CoverageTechnique | null>(null);
  const q = useQuery({ queryKey: ["coverage", lab, scenario], queryFn: () => api.coverage({ lab, scenario }), retry: 0, refetchInterval: 20_000 });
  const d = q.data;
  const exportCsv = (): void => {
    const rows = ["Tactic,Technique,Name,Status,Runs"];
    for (const c of d?.columns ?? []) for (const t of c.techniques) rows.push([c.label, t.technique, `"${t.name.replace(/"/g, '""')}"`, STATUS_LABEL[t.status], t.runs].join(","));
    downloadString(rows.join("\n"), "detection-coverage.csv", "text/csv");
  };
  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <div className="mr-2">
            <h1 className="text-lg font-semibold">Detection coverage</h1>
            <p className="text-xs text-muted-foreground">Which techniques your SIEM caught when you tested them.</p>
          </div>
          <div role="tablist" aria-label="View" className="inline-flex gap-0.5 rounded-md border border-line bg-bg-2 p-0.5">
            {(["matrix", "rules"] as const).map((t) => (
              <button key={t} type="button" role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={cn("rounded px-3 py-1 text-sm outline-none focus-visible:ring-2 focus-visible:ring-info", tab === t ? "bg-elev font-medium shadow-sm" : "text-ink-mute")}>
                {t === "matrix" ? "Matrix" : "Rules"}
              </button>
            ))}
          </div>
          {tab === "matrix" && (
            <>
              <select aria-label="Scenario" className={sel} value={scenario} onChange={(e) => setScenario(e.target.value)}>
                <option value="">All scenarios</option>
                {(d?.scenarios ?? []).map((s) => <option key={s.id} value={s.id}>{s.title}</option>)}
              </select>
              <select aria-label="Lab" className={sel} value={lab} onChange={(e) => setLab(Number(e.target.value))}>
                <option value={0}>All labs</option>
                {(d?.labs ?? []).map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
              </select>
              <Button variant="outline" size="sm" className="ml-auto" onClick={exportCsv} disabled={!d}><Download className="size-4" aria-hidden="true" />Export coverage</Button>
            </>
          )}
        </div>
        {q.isError && <Callout tone="bad" title="Could not load coverage">The API did not answer. Check that it is running.</Callout>}
        {tab === "rules" ? (
          <Callout tone="info" title="Rules are not built yet">Sigma rules, their converted queries and the Elastic and Splunk results need a rule engine that is not part of LabForge yet. Detection here comes from Wazuh alerts only.</Callout>
        ) : d && (
          <>
            <p className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span><b className="text-ink">{d.counts.detected}</b> detected</span>
              <span><b className="text-ink">{d.counts.missed}</b> missed</span>
              <span><b className="text-ink">{d.counts["not-run"]}</b> not run</span>
              <span>Green: detected. Red outline: missed. Grey: not run.</span>
            </p>
            <div className="grid gap-3 overflow-x-auto pb-2" style={{ gridAutoFlow: "column", gridAutoColumns: "minmax(150px, 1fr)" }}>
              {d.columns.map((c) => {
                const tactic = TACTICS.find((t) => t.id === c.id);
                return (
                  <section key={c.id} aria-label={c.label} className="grid content-start gap-1.5">
                    <h2 className="rounded-md px-2 py-1.5 text-xs font-semibold text-white" style={{ background: tactic ? `var(${tactic.color})` : "var(--ink-mute)" }}>{c.label}</h2>
                    {c.techniques.map((t) => (
                      <button key={t.technique} type="button" onClick={() => setOpen(t)} className={cn("flex items-center justify-between gap-2 rounded-md border px-2 py-1.5 text-left text-xs outline-none focus-visible:ring-2 focus-visible:ring-info", CELL[t.status])} aria-label={`${t.technique} ${t.name}, ${STATUS_LABEL[t.status]}`}>
                        <span><span className="font-mono">{t.technique}</span>{t.name && <span className="block text-[11px] text-ink-mute">{t.name}</span>}</span>
                        <span aria-hidden="true">{MARK[t.status]}</span>
                      </button>
                    ))}
                  </section>
                );
              })}
            </div>
            {d.columns.length === 0 && <p className="text-sm text-muted-foreground">No techniques match these filters.</p>}
            <p className="mt-4 text-xs text-muted-foreground">Detected means a Wazuh alert on that machine named the technique after an Atomic test ran. Scenario steps are listed but their detection is not recorded yet.</p>
          </>
        )}
      </div>
      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent className="w-[480px] max-w-full overflow-auto">
          <SheetHeader>
            <SheetTitle>{open ? `${open.technique} ${open.name}` : ""}</SheetTitle>
            <SheetDescription>{open ? STATUS_LABEL[open.status] : ""}{open && open.runs > 0 ? ` · ${open.runs} ${open.runs === 1 ? "run" : "runs"}` : ""}</SheetDescription>
          </SheetHeader>
          {open && (
            <div className="mt-4 grid gap-4 text-sm">
              <div><h3 className="mb-1 text-xs font-semibold text-ink-mute">Scenarios</h3>{open.scenarios.length ? <ul className="space-y-1">{open.scenarios.map((s) => <li key={`${s.id}${s.step}`}>{s.title}, step {s.step}</li>)}</ul> : <p className="text-ink-mute">No scenario uses this technique.</p>}</div>
              <div><h3 className="mb-1 text-xs font-semibold text-ink-mute">Atomic tests run</h3>{open.tests.length ? <ul className="space-y-1">{open.tests.map((t) => <li key={t}>{t}</li>)}</ul> : <p className="text-ink-mute">None yet. Run one from a machine&apos;s menu on the Live tab.</p>}</div>
              <div><h3 className="mb-1 text-xs font-semibold text-ink-mute">Rules that fired</h3>{open.rules.length ? <ul className="space-y-1">{open.rules.map((r) => <li key={`${r.lab}${r.rule_id}`}>Wazuh rule <span className="font-mono">{r.rule_id}</span>: {r.description} <span className="text-ink-mute">({r.lab})</span></li>)}</ul> : <p className="text-ink-mute">No alert was seen.</p>}{open.status === "missed" && open.why && <p className="mt-2 text-ink-dim">Why: {open.why.message}</p>}</div>
            </div>
          )}
        </SheetContent>
      </Sheet>
    </>
  );
}
