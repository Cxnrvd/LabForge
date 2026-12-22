"use client";

/** Scenario editor: build a timed scenario on a timeline. Checked and saved through /api/v1/scenarios. */

import * as React from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";
import { ACTION_LABEL, FIELDS, blankScenario, clock, newStep, parseClock, formatOffset, parseOffset, position, rulerLength, sortSteps, type DraftScenario, type DraftStep } from "@/lib/scenario-editor";
import { cn } from "@/lib/utils/cn";

const sel = "h-9 w-full rounded-md border border-line bg-bg-1 px-2 text-sm";
const area = "min-h-16 w-full rounded-md border border-line bg-bg-1 p-2 font-mono text-xs";

function ScenarioEditorPageInner(): React.ReactElement {
  const params = useSearchParams();
  const editId = params?.get("id") ?? null;
  const loaded = useQuery({ queryKey: ["scenario-spec", editId], queryFn: () => api.scenarioSpec(editId!), enabled: !!editId, retry: 0 });
  const blocks = useQuery({ queryKey: ["scenario-blocks"], queryFn: () => api.scenarioBlocks(), staleTime: Infinity });
  const [spec, setSpec] = React.useState<DraftScenario>(blankScenario);
  const [sel1, setSel] = React.useState<number | null>(0);
  const [tab, setTab] = React.useState<"timeline" | "questions" | "setup" | "yaml">("timeline");
  const [search, setSearch] = React.useState("");
  const [zoom, setZoom] = React.useState(1);
  const [check, setCheck] = React.useState<{ valid: boolean; problems: string[]; yaml: string | null } | null>(null);
  const [saving, setSaving] = React.useState(false);
  React.useEffect(() => { if (loaded.data) { setSpec(loaded.data.spec as DraftScenario); setSel(0); } }, [loaded.data]);

  // Check after every change, a moment after typing stops.
  React.useEffect(() => {
    const t = setTimeout(() => { void api.validateScenario(spec).then(setCheck).catch(() => setCheck(null)); }, 400);
    return () => clearTimeout(t);
  }, [spec]);

  const slots = Object.keys(spec.slots);
  const total = rulerLength(spec.steps);
  const step = sel1 != null ? spec.steps[sel1] : undefined;
  const patch = (p: Partial<DraftScenario>) => setSpec((s) => ({ ...s, ...p }));
  const setStep = (i: number, p: Partial<DraftStep>) => {
    const steps = spec.steps.map((s, k) => (k === i ? { ...s, ...p } : s));
    const moved = steps[i]!;
    const sorted = sortSteps(steps);
    patch({ steps: sorted });
    setSel(sorted.indexOf(moved));
  };
  const addBlock = (id: string) => {
    if (id === "question") {
      patch({ questions: [...spec.questions, { id: `q${spec.questions.length + 1}`, text: "Question", answer: "answer", points: 1 }] });
      return setTab("questions");
    }
    const last = Math.max(0, ...spec.steps.map((s) => parseOffset(s.at) ?? 0));
    const ns = newStep(id, spec.steps.length ? last + 30 : 0, slots[0] ?? null);
    const sorted = sortSteps([...spec.steps, ns]);
    patch({ steps: sorted });
    setSel(sorted.indexOf(ns));
    setTab("timeline");
  };
  const save = async () => {
    setSaving(true);
    try { await api.saveScenario(spec); notify.success("Scenario saved", { description: "It is in the library now." }); }
    catch (e) { const a = e as ApiError; notify.error("Could not save", { description: a.detail }); }
    finally { setSaving(false); }
  };

  const groups = React.useMemo(() => {
    const m = new Map<string, NonNullable<typeof blocks.data>["blocks"]>();
    for (const b of blocks.data?.blocks ?? []) if (!search || `${b.title} ${b.description}`.toLowerCase().includes(search.toLowerCase())) m.set(b.group, [...(m.get(b.group) ?? []), b]);
    return [...m.entries()];
  }, [blocks, search]);
  const laneOf = (s: DraftStep) => (s.do === "inject" ? "Messages to teams" : (s.host ?? ""));
  const lanes = ["Messages to teams", ...slots];
  const ticks = Array.from({ length: Math.floor(total / 60) + 1 }, (_, i) => i * 60);
  const problems = check?.problems ?? [];

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-2">
          <Link className="text-sm underline" href="/scenarios">Scenarios</Link>
          <Input aria-label="Scenario title" className="w-72" value={spec.title} onChange={(e) => patch({ title: e.target.value })} />
          <span className="font-mono text-xs text-muted-foreground">{spec.id}</span>
          <span className="grow" />
          <span role="status" className={cn("text-xs", check?.valid ? "text-success-fg" : "text-danger-fg")}>{check == null ? "Checking…" : check.valid ? "No problems" : `${problems.length} problem${problems.length === 1 ? "" : "s"}`}</span>
          <Button onClick={() => void save()} disabled={!check?.valid} loading={saving}>Save</Button>
        </div>
        <div className="grid min-h-0 flex-1 grid-cols-1 xl:grid-cols-[210px_minmax(0,1fr)_300px]">
          <aside aria-label="Building blocks" className="overflow-auto border-r border-line p-3">
            <Input aria-label="Search blocks" placeholder="Search blocks" value={search} onChange={(e) => setSearch(e.target.value)} />
            {groups.map(([g, list]) => (
              <section key={g} className="mt-3"><h3 className="text-xs font-semibold uppercase text-muted-foreground">{g}</h3>
                <ul className="mt-1 space-y-1">{list.map((b) => <li key={b.id}><button type="button" onClick={() => addBlock(b.id)} className="w-full rounded-md border border-line px-2 py-1.5 text-left text-sm hover:border-info" title={b.description}>{b.title}</button></li>)}</ul>
              </section>
            ))}
          </aside>

          <section className="min-w-0 overflow-auto p-3">
            <div role="tablist" aria-label="Editor" className="mb-3 flex gap-1">
              {([["timeline", "Timeline"], ["questions", `Questions (${spec.questions.length})`], ["setup", "Setup"], ["yaml", "YAML"]] as const).map(([k, l]) => <Button key={k} role="tab" aria-selected={tab === k} size="sm" variant={tab === k ? "default" : "secondary"} onClick={() => setTab(k)}>{l}</Button>)}
            </div>
            {tab === "timeline" && (
              <div>
                <div className="mb-2 flex items-center gap-2 text-xs"><Button size="sm" variant="secondary" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.5, z - 0.5))}>−</Button><Button size="sm" variant="secondary" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(4, z + 0.5))}>+</Button><span>{clock(total)} long</span></div>
                <div style={{ width: `${zoom * 100}%`, minWidth: 600 }}>
                  <div className="relative ml-28 h-6 border-b border-line text-[10px] text-muted-foreground" aria-hidden="true">{ticks.map((t) => <span key={t} className="absolute" style={{ left: `${(t / total) * 100}%` }}>T+{clock(t)}</span>)}</div>
                  {lanes.map((lane) => (
                    <div key={lane} className="flex items-stretch border-b border-line">
                      <div className="w-28 shrink-0 py-3 pr-2 text-xs font-medium">{lane}{lane !== "Messages to teams" && <span className="block font-normal text-muted-foreground">{spec.slots[lane]?.description || ""}</span>}</div>
                      <div className="relative h-14 flex-1">
                        {spec.steps.map((s, i) => laneOf(s) === lane && (
                          <button key={i} type="button" aria-pressed={sel1 === i} onClick={() => setSel(i)} style={{ left: `${position(s.at, total)}%` }}
                            className={cn("absolute top-2 max-w-24 truncate rounded-md border px-2 py-1 text-left text-xs", s.do === "decoy" && "border-dashed", sel1 === i ? "border-info bg-info-t" : "border-line bg-bg-2")}>
                            {s.name}{s.technique && <span className="ml-1 font-mono text-[10px]">{s.technique}</span>}
                          </button>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
                <p className="mt-3 text-xs text-muted-foreground">Add blocks from the left. Select one to edit it on the right. Change its time there; dragging is not built.</p>
              </div>
            )}
            {tab === "questions" && (
              <div className="space-y-3">
                {spec.questions.length === 0 && <p className="text-sm text-muted-foreground">No questions yet. Add one from the blocks on the left.</p>}
                {spec.questions.map((q, i) => (
                  <fieldset key={i} className="grid gap-2 rounded-md border border-line p-3">
                    <legend className="px-1 text-xs">Question {i + 1}</legend>
                    <Label>Text<textarea className={area} value={q.text} onChange={(e) => patch({ questions: spec.questions.map((x, k) => (k === i ? { ...x, text: e.target.value } : x)) })} /></Label>
                    <Label>Answer (may use {"{{ seed.name }}"})<Input value={q.answer} onChange={(e) => patch({ questions: spec.questions.map((x, k) => (k === i ? { ...x, answer: e.target.value } : x)) })} /></Label>
                    <div className="flex items-end gap-2"><Label>Points<Input type="number" min={0} max={100} value={q.points} onChange={(e) => patch({ questions: spec.questions.map((x, k) => (k === i ? { ...x, points: Number(e.target.value) } : x)) })} /></Label><span className="grow" /><Button size="sm" variant="ghost" onClick={() => patch({ questions: spec.questions.filter((_, k) => k !== i) })}>Remove question</Button></div>
                  </fieldset>
                ))}
              </div>
            )}
            {tab === "setup" && (
              <div className="grid max-w-xl gap-3">
                <Label>Id (file name)<Input value={spec.id} disabled={!!editId} onChange={(e) => patch({ id: e.target.value })} /></Label>
                <Label>Difficulty<select className={sel} value={spec.difficulty} onChange={(e) => patch({ difficulty: e.target.value })}><option value="intro">Intro</option><option value="intermediate">Intermediate</option><option value="advanced">Advanced</option></select></Label>
                <Label>Description<textarea className={area} value={spec.description ?? ""} onChange={(e) => patch({ description: e.target.value })} /></Label>
                <Label>Briefing for teams<textarea className={area} value={spec.briefing ?? ""} onChange={(e) => patch({ briefing: e.target.value })} /></Label>
                <h3 className="text-sm font-medium">Machines the scenario needs</h3>
                {slots.map((name) => (
                  <div key={name} className="flex items-end gap-2">
                    <span className="w-28 font-mono text-xs">{name}</span>
                    <Label className="flex-1">Kind<select className={sel} value={spec.slots[name]?.types?.[0] ?? spec.slots[name]?.os_family ?? "any"} onChange={(e) => { const v = e.target.value; const next = { ...spec.slots, [name]: v === "any" ? {} : v === "linux" || v === "windows" ? { os_family: v } : { types: [v] } }; patch({ slots: next as DraftScenario["slots"] }); }}>{["any", "attacker", "server", "workstation", "domain_controller", "linux", "windows"].map((v) => <option key={v}>{v}</option>)}</select></Label>
                    <Button size="sm" variant="ghost" disabled={slots.length < 2 || spec.steps.some((s) => s.host === name)} title={spec.steps.some((s) => s.host === name) ? "A step uses this machine" : undefined} onClick={() => { const { [name]: _gone, ...rest } = spec.slots; void _gone; patch({ slots: rest }); }}>Remove</Button>
                  </div>
                ))}
                <AddSlot existing={slots} onAdd={(n) => patch({ slots: { ...spec.slots, [n]: {} } })} />
              </div>
            )}
            {tab === "yaml" && (check?.yaml ? <pre tabIndex={0} aria-label="The scenario file" className="max-h-[70vh] overflow-auto rounded-md bg-bg-2 p-3 text-xs">{check.yaml}</pre> : <p className="text-sm text-muted-foreground">Fix the problems to see the file.</p>)}
            {problems.length > 0 && tab !== "yaml" && (
              <div role="alert" className="mt-4 rounded-md border border-danger p-3 text-sm"><strong>Problems</strong><ul className="mt-1 list-disc pl-5">{problems.map((p) => <li key={p}>{p}</li>)}</ul></div>
            )}
          </section>

          <aside aria-label="Selected step" className="overflow-auto border-l border-line p-3">
            {!step || sel1 == null ? <p className="text-sm text-muted-foreground">Select a step on the timeline.</p> : (
              <div className="grid gap-3">
                <Label>Name<Input value={step.name} onChange={(e) => setStep(sel1, { name: e.target.value })} /></Label>
                <Label>Kind<select className={sel} value={step.do} onChange={(e) => { const n = newStep(e.target.value, parseOffset(step.at) ?? 0, step.host ?? slots[0] ?? null); setStep(sel1, { do: n.do, with: n.with, host: n.host }); }}>{Object.entries(ACTION_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Label>
                {step.do !== "inject" && <Label>Runs on<select className={sel} value={step.host ?? ""} onChange={(e) => setStep(sel1, { host: e.target.value })}>{slots.map((s) => <option key={s}>{s}</option>)}</select></Label>}
                <Label>Time (mm:ss)<TimeField seconds={parseOffset(step.at) ?? 0} onChange={(s) => setStep(sel1, { at: formatOffset(s) })} /></Label>
                {(FIELDS[step.do] ?? []).map((f) => (
                  <Label key={f.key}>{f.label}{f.multiline ? <textarea className={area} value={step.with[f.key] ?? ""} onChange={(e) => setStep(sel1, { with: { ...step.with, [f.key]: e.target.value } })} /> : <Input className="font-mono" value={step.with[f.key] ?? ""} onChange={(e) => setStep(sel1, { with: { ...step.with, [f.key]: e.target.value } })} />}</Label>
                ))}
                {["exec", "http", "wait_for"].includes(step.do) && <Label>Output must match (regular expression)<Input className="font-mono" value={step.expect_regex ?? ""} onChange={(e) => setStep(sel1, { expect_regex: e.target.value || null })} /></Label>}
                <Label>Time limit (seconds)<Input type="number" min={1} max={900} value={step.timeout ?? 60} onChange={(e) => setStep(sel1, { timeout: Number(e.target.value) })} /></Label>
                <Label>ATT&amp;CK technique<Input className="w-32 font-mono" placeholder="T1083" value={step.technique ?? ""} onChange={(e) => setStep(sel1, { technique: e.target.value || null })} /></Label>
                <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!step.continue_on_error} onChange={(e) => setStep(sel1, { continue_on_error: e.target.checked })} /> Carry on if this step fails</label>
                <Button variant="secondary" size="sm" onClick={() => { patch({ steps: spec.steps.filter((_, k) => k !== sel1) }); setSel(null); }}>Delete this step</Button>
              </div>
            )}
          </aside>
        </div>
      </div>
    </>
  );
}

function TimeField({ seconds, onChange }: { seconds: number; onChange: (s: number) => void }): React.ReactElement {
  const [text, setText] = React.useState(clock(seconds));
  React.useEffect(() => setText(clock(seconds)), [seconds]);
  const bad = parseClock(text) == null;
  return <Input className="w-28 font-mono" aria-invalid={bad} value={text} onChange={(e) => { setText(e.target.value); const v = parseClock(e.target.value); if (v != null) onChange(v); }} />;
}

function AddSlot({ existing, onAdd }: { existing: string[]; onAdd: (name: string) => void }): React.ReactElement {
  const [n, setN] = React.useState("");
  const ok = /^[a-z][a-z0-9_]{0,31}$/.test(n) && !existing.includes(n) && !["lab", "seed", "hosts", "params"].includes(n);
  return <div className="flex items-end gap-2"><Label>New machine name<Input value={n} placeholder="mail" onChange={(e) => setN(e.target.value)} /></Label><Button size="sm" disabled={!ok} onClick={() => { onAdd(n); setN(""); }}>Add machine</Button></div>;
}

export default function ScenarioEditorPage(): React.ReactElement {
  // useSearchParams needs a Suspense boundary for the production build to prerender the page.
  return (
    <React.Suspense fallback={null}>
      <ScenarioEditorPageInner />
    </React.Suspense>
  );
}
