"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { KeyValue } from "@/components/ui/kv";
import { Sheet, SheetBody, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { SwitchRow } from "@/components/ui/switch";
import { TabCount, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { notify } from "@/components/ui/toaster";
import { TacticChip } from "@/components/ui/tactic-chip";
import { api, type ScenarioSummary } from "@/lib/api/client";
import { TACTICS } from "@/lib/attack";
import { DIFFICULTY_LABEL } from "@/lib/scenario-library";
import { clockT, span } from "@/lib/scenario";
import { errDetail } from "@/components/monitor/scenario/setup";

/** The library drawer: overview, steps, questions, the parts it needs and the values it seeds. */
export function ScenarioDrawer({
  scenario,
  onClose,
  onUse,
}: {
  scenario: ScenarioSummary | null;
  onClose: () => void;
  onUse: (s: ScenarioSummary) => void;
}): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["scenario", scenario?.id], queryFn: () => api.getScenario(scenario!.id), enabled: !!scenario });
  const [tab, setTab] = React.useState("overview");
  const [commands, setCommands] = React.useState(false);
  const [answers, setAnswers] = React.useState(false);
  React.useEffect(() => {
    setTab("overview");
    setCommands(false);
    setAnswers(false);
  }, [scenario?.id]);
  const remove = useMutation({
    mutationFn: () => api.removeScenario(scenario!.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["scenarios"] });
      notify.success("Scenario removed");
      onClose();
    },
    onError: (e) => notify.error("Could not remove it", { description: errDetail(e) }),
  });
  const d = q.data;
  return (
    <Sheet open={!!scenario} onOpenChange={(o) => !o && onClose()}>
      <SheetContent wide aria-describedby={undefined}>
        {scenario && (
          <>
            <SheetHeader>
              <SheetTitle>{scenario.title}</SheetTitle>
              <SheetDescription className="font-mono">{scenario.id}</SheetDescription>
            </SheetHeader>
            <SheetBody className="py-3">
              {q.isPending ? (
                <Skeleton className="h-40" />
              ) : q.isError || !d ? (
                <p className="text-xs text-err-fg">Could not load this scenario.</p>
              ) : (
                <Tabs value={tab} onValueChange={setTab}>
                  <TabsList>
                    <TabsTrigger value="overview">Overview</TabsTrigger>
                    <TabsTrigger value="steps">
                      Steps <TabCount>{d.steps}</TabCount>
                    </TabsTrigger>
                    <TabsTrigger value="questions">
                      Questions <TabCount>{d.questions}</TabCount>
                    </TabsTrigger>
                    <TabsTrigger value="slots">
                      Slots <TabCount>{d.slot_list.length}</TabCount>
                    </TabsTrigger>
                    <TabsTrigger value="seeded">
                      Seeded values <TabCount>{d.param_list.length}</TabCount>
                    </TabsTrigger>
                  </TabsList>

                  <TabsContent value="overview" className="space-y-4 pt-3">
                    <p className="text-[13px] text-ink-dim">{d.description}</p>
                    {d.briefing && (
                      <div>
                        <h3 className="mb-1 text-xs font-semibold">Briefing</h3>
                        <p className="text-[13px] text-ink-dim">{d.briefing}</p>
                      </div>
                    )}
                    <KeyValue
                      items={[
                        ...(d.cves.length ? [{ label: "CVE", value: <span className="font-mono">{d.cves.join(", ")}</span> }] : []),
                        { label: "Difficulty", value: DIFFICULTY_LABEL[d.difficulty] },
                        { label: "Time", value: `About ${span(d.duration_seconds)}` },
                        { label: "Needs", value: <span className="font-mono">{d.needs.map((n) => n.text).join(", ")}</span> },
                        { label: "Source", value: d.source === "imported" ? "Imported" : "Bundled with LabForge" },
                      ]}
                    />
                  </TabsContent>

                  <TabsContent value="steps" className="pt-3">
                    <SwitchRow label="Show commands" hint="The instructor's view of what each step runs." checked={commands} onCheckedChange={setCommands} />
                    <ol className="m-0 mt-3 list-none space-y-2 p-0">
                      {d.step_list.map((s, i) => {
                        const tactic = TACTICS.find((t) => t.id === s.tactic);
                        return (
                          <li key={i} className="rounded-lg border border-line bg-bg-1 p-3">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-[11px] text-ink-mute">{clockT(parseOffsetSeconds(s.at))}</span>
                              <span className="text-[13px] font-medium">{s.name}</span>
                              {s.action === "decoy" && <span className="rounded border border-dashed border-line-2 px-1.5 text-[11px] text-ink-mute">Decoy (harmless)</span>}
                              {s.technique && (tactic ? <TacticChip tactic={{ ...tactic, technique: s.technique }} className="ml-auto" /> : <span className="ml-auto font-mono text-[11px] text-ink-mute">{s.technique}</span>)}
                            </div>
                            {s.host && <div className="font-mono text-[11px] text-ink-mute">{s.host}</div>}
                            {commands && s.command && <pre className="mt-2 overflow-auto rounded bg-bg-2 p-2 font-mono text-[11px]">{s.command}</pre>}
                          </li>
                        );
                      })}
                    </ol>
                  </TabsContent>

                  <TabsContent value="questions" className="pt-3">
                    {d.question_list.length === 0 ? (
                      <p className="text-[13px] text-ink-mute">This scenario has no questions.</p>
                    ) : (
                      <>
                        <SwitchRow label="Show answers" hint="Answers are worked out from the seed when it runs. These are the templates." checked={answers} onCheckedChange={setAnswers} />
                        <ol className="m-0 mt-3 list-none space-y-2 p-0">
                          {d.question_list.map((qq) => (
                            <li key={qq.id} className="rounded-lg border border-line bg-bg-1 p-3">
                              <div className="flex items-start gap-2">
                                <span className="flex-1 text-[13px]">{qq.text}</span>
                                <span className="rounded bg-bg-2 px-1.5 font-mono text-[11px] text-ink-mute">{qq.points} pts</span>
                              </div>
                              {answers && <div className="mt-1 font-mono text-xs text-ok-fg">{qq.answer}</div>}
                            </li>
                          ))}
                        </ol>
                      </>
                    )}
                  </TabsContent>

                  <TabsContent value="slots" className="pt-3">
                    <ul className="m-0 list-none space-y-2 p-0">
                      {d.slot_list.map((s) => (
                        <li key={s.slot} className="rounded-lg border border-line bg-bg-1 p-3">
                          <div className="flex items-baseline gap-2">
                            <span className="font-mono text-[13px] font-medium">{s.slot}</span>
                            <span className="text-xs text-ink-mute">{s.needs}</span>
                          </div>
                          {s.description && <p className="mt-1 text-xs text-ink-dim">{s.description}</p>}
                          <p className="mt-1 text-[11px] text-ink-mute">{[s.os_family && `${s.os_family} only`, s.types.length > 0 && `type ${s.types.join(" or ")}`].filter(Boolean).join(" · ") || "Any operating system"}</p>
                        </li>
                      ))}
                    </ul>
                  </TabsContent>

                  <TabsContent value="seeded" className="pt-3">
                    {d.param_list.length === 0 ? (
                      <p className="text-[13px] text-ink-mute">This scenario draws no values from the seed.</p>
                    ) : (
                      <ul className="m-0 list-none divide-y divide-line p-0">
                        {d.param_list.map((p) => (
                          <li key={p.name} className="flex items-baseline gap-3 py-2">
                            <span className="font-mono text-[13px]">{p.name}</span>
                            <span className="rounded bg-bg-2 px-1.5 text-[11px] text-ink-mute">{p.kind}</span>
                            <span className="text-xs text-ink-mute">{p.description}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </TabsContent>
                </Tabs>
              )}
            </SheetBody>
            <SheetFooter>
              {scenario.source === "imported" && (
                <Button variant="ghost" className="mr-auto text-err-fg" loading={remove.isPending} onClick={() => remove.mutate()}>
                  Remove
                </Button>
              )}
              <Button variant="ghost" onClick={onClose}>
                Close
              </Button>
              <Button onClick={() => onUse(scenario)}>Use in a lab</Button>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}

/** "+1m30s" style offsets as seconds, for display. */
export function parseOffsetSeconds(text: string): number {
  const m = /^\+?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/.exec(text.trim());
  if (m && (m[1] || m[2] || m[3])) return Number(m[1] ?? 0) * 3600 + Number(m[2] ?? 0) * 60 + Number(m[3] ?? 0);
  const n = Number(text.replace("+", ""));
  return Number.isFinite(n) ? n : 0;
}
