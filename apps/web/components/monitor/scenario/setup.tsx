"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Dices, Play } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Segmented } from "@/components/ui/segmented";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SwitchRow } from "@/components/ui/switch";
import { api, type ApiError, type ScenarioNoise, type ScenarioPlan, type ScenarioRun } from "@/lib/api/client";
import { SPEEDS, clockT, durationAt, toLocalInput } from "@/lib/scenario";

export function errDetail(e: unknown): string {
  const err = e as ApiError | undefined;
  const problems = (err?.extra?.problems as string[] | undefined) ?? [];
  return problems.length ? problems.join("\n") : (err?.detail ?? "Request failed");
}

function Card({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }): React.ReactElement {
  return (
    <section className="rounded-xl border border-line bg-elev p-4">
      <div className="mb-3 flex items-baseline gap-3">
        <h3 className="text-sm font-semibold">{title}</h3>
        {aside && <span className="ml-auto text-xs text-ink-mute">{aside}</span>}
      </div>
      {children}
    </section>
  );
}

/** Pick a scenario, bind its parts to machines, choose how it runs, then start it. */
export function ScenarioSetup({
  labId,
  hostnames,
  labRunning,
  isDocker,
  initialScenario,
  onStarted,
}: {
  labId: number;
  hostnames: string[];
  labRunning: boolean;
  isDocker: boolean;
  initialScenario?: string;
  onStarted: (run: ScenarioRun) => void;
}): React.ReactElement {
  const list = useQuery({ queryKey: ["scenarios"], queryFn: () => api.listScenarios(), staleTime: 5 * 60_000 });
  const [scenario, setScenario] = React.useState(initialScenario ?? "");
  const [seedText, setSeedText] = React.useState("");
  const [bindings, setBindings] = React.useState<Record<string, string>>({});
  const [speed, setSpeed] = React.useState<(typeof SPEEDS)[number]["value"]>("1");
  const [pauseOnFail, setPauseOnFail] = React.useState(false);
  const [noiseOn, setNoiseOn] = React.useState(false);
  const [noise, setNoise] = React.useState<ScenarioNoise>("medium");
  const [fixedTime, setFixedTime] = React.useState(false);
  const [labTime, setLabTime] = React.useState("");
  const [plan, setPlan] = React.useState<ScenarioPlan | null>(null);
  const [problem, setProblem] = React.useState<string | null>(null);

  const scenarios = React.useMemo(() => list.data?.scenarios ?? [], [list.data]);
  React.useEffect(() => {
    if (!scenario && scenarios[0]) setScenario(scenarios[0].id);
  }, [scenario, scenarios]);
  const chosen = scenarios.find((s) => s.id === scenario);
  const seed = seedText.trim() === "" ? (plan?.scenario_id === scenario ? plan.seed : null) : Number(seedText);

  // Preview whenever the choice changes: which machine fills each part, or why none can.
  const previewKey = JSON.stringify([scenario, seedText, bindings]);
  React.useEffect(() => {
    if (!scenario) return;
    let cancelled = false;
    api
      .previewScenario(labId, { scenario, seed: seedText.trim() === "" ? null : Number(seedText), bindings })
      .then((p) => {
        if (!cancelled) {
          setPlan(p);
          setProblem(null);
        }
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setPlan(null);
          setProblem(errDetail(e));
        }
      });
    return () => {
      cancelled = true;
    };
    // The key stands for the inputs.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [labId, previewKey]);

  const speedChoice = SPEEDS.find((s) => s.value === speed) ?? SPEEDS[0];
  const start = useMutation({
    mutationFn: () =>
      api.startScenario(labId, {
        scenario,
        seed,
        bindings,
        time_scale: speedChoice.scale,
        pause_on_fail: pauseOnFail,
        noise: noiseOn ? noise : null,
        lab_time: fixedTime && labTime ? labTime : null,
      }),
    onSuccess: onStarted,
    onError: (e) => setProblem(errDetail(e)),
  });

  const slots = chosen ? Object.entries(chosen.slots) : [];
  const canStart = !!plan && labRunning && !start.isPending && (!fixedTime || !!labTime);

  return (
    <div className="space-y-4">
      {!labRunning && (
        <Callout
          tone="warn"
          title="The lab is not running"
          action={
            <Button asChild size="sm" variant="secondary">
              <Link href="/labs">Open the lab</Link>
            </Button>
          }
        >
          Build the lab and wait for all machines, then start the scenario. You can still preview one.
        </Callout>
      )}

      <Card title={chosen?.title ?? "Scenario"}>
        <div className="grid gap-3">
          <div className="flex flex-wrap items-end gap-3">
            <div className="grid min-w-56 flex-1 gap-1.5">
              <Label htmlFor="scenario">Scenario</Label>
              <Select
                value={scenario}
                onValueChange={(v) => {
                  setScenario(v);
                  setBindings({});
                }}
              >
                <SelectTrigger id="scenario">
                  <SelectValue placeholder={list.isPending ? "Loading…" : "Pick a scenario"} />
                </SelectTrigger>
                <SelectContent>
                  {scenarios.map((s) => (
                    <SelectItem key={s.id} value={s.id}>
                      {s.title}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          {chosen && (
            <p className="text-xs text-ink-mute">
              {chosen.steps} steps · about {Math.ceil(chosen.duration_seconds / 60)} min · {chosen.questions} questions · {chosen.points} points
            </p>
          )}
          {chosen && <p className="text-[13px] text-ink-dim">{chosen.description}</p>}
          <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(150px,1fr))]">
            {slots.map(([slot, spec]) => {
              const value = bindings[slot] ?? plan?.hosts[slot]?.hostname ?? "";
              return (
                <div key={slot} className="grid gap-1.5">
                  <Label htmlFor={`slot-${slot}`} className="capitalize">
                    {slot}
                  </Label>
                  <Select value={value} onValueChange={(v) => setBindings((b) => ({ ...b, [slot]: v }))}>
                    <SelectTrigger id={`slot-${slot}`}>
                      <SelectValue placeholder="No matching machine" />
                    </SelectTrigger>
                    <SelectContent>
                      {hostnames.map((h) => (
                        <SelectItem key={h} value={h}>
                          {h}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                  {spec.description && <p className="text-[11px] text-ink-mute">{spec.description}</p>}
                </div>
              );
            })}
          </div>
          {problem && (
            <p role="alert" className="whitespace-pre-wrap text-xs text-err-fg">
              {problem}
            </p>
          )}
        </div>
      </Card>

      {plan && (
        <Card title="Briefing and timeline" aside={`Seed ${plan.seed}`}>
          {plan.briefing && <p className="mb-3 text-[13px] text-ink-dim">{plan.briefing}</p>}
          <ol className="m-0 list-none space-y-1 p-0 text-xs">
            {plan.steps.map((s) => (
              <li key={s.index} className="flex gap-3">
                <span className="w-20 shrink-0 font-mono text-ink-mute">{clockT(s.at)}</span>
                <span className="w-20 shrink-0 truncate font-mono">{s.host ?? "n/a"}</span>
                <span>{s.name}</span>
              </li>
            ))}
          </ol>
        </Card>
      )}

      <Card title="Seeded values" aside="Different for each run">
        {plan?.seeded && plan.seeded.length > 0 ? (
          <dl className="m-0 grid gap-x-6 gap-y-2 text-[13px] [grid-template-columns:repeat(auto-fit,minmax(220px,1fr))]">
            {plan.seeded.map((v) => (
              <div key={v.name}>
                <dt className="text-xs text-ink-mute">{v.description || v.name}</dt>
                <dd className="m-0 break-all font-mono">{v.value}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="text-xs text-ink-mute">This scenario draws no values from the seed.</p>
        )}
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <div className="grid gap-1.5">
            <Label htmlFor="seed">Seed</Label>
            <Input id="seed" className="w-36 font-mono" inputMode="numeric" placeholder={plan ? String(plan.seed) : "random"} value={seedText} onChange={(e) => setSeedText(e.target.value.replace(/[^0-9]/g, ""))} />
          </div>
          <Button variant="secondary" onClick={() => setSeedText(String(Math.floor(Math.random() * 999_999) + 1))}>
            <Dices aria-hidden="true" /> Randomise
          </Button>
          <p className="basis-full text-[11px] text-ink-mute">Same seed, same file names and accounts.</p>
        </div>
      </Card>

      <Card title="Background noise">
        <SwitchRow
          label="Add normal traffic and log lines"
          hint="DNS lookups, local web requests and session lines on the machines, so the attack is not the only thing in the logs. The lines are tagged labforge-noise."
          checked={noiseOn}
          onCheckedChange={setNoiseOn}
        />
        {noiseOn && (
          <div className="mt-3 grid gap-1.5">
            <Label id="noise-level">Noise level</Label>
            <Segmented
              aria-label="Noise level"
              value={noise}
              onChange={setNoise}
              options={[
                { value: "low", label: "Low" },
                { value: "medium", label: "Medium" },
                { value: "high", label: "High" },
              ]}
            />
          </div>
        )}
      </Card>

      <Card title="Lab clock">
        <div className="grid gap-1.5">
          <Label id="clock-mode">Run the scenario at</Label>
          <Segmented
            aria-label="Run the scenario at"
            value={fixedTime ? "fixed" : "real"}
            onChange={(v) => setFixedTime(v === "fixed")}
            options={[
              { value: "real", label: "Real time" },
              { value: "fixed", label: "Fixed lab time", disabled: isDocker },
            ]}
          />
        </div>
        {fixedTime && (
          <div className="mt-3 grid gap-1.5">
            <Label htmlFor="lab-time">Lab date and time</Label>
            <Input id="lab-time" type="datetime-local" className="w-64" value={toLocalInput(labTime)} onChange={(e) => setLabTime(e.target.value)} />
          </div>
        )}
        <p className="mt-2 text-xs text-ink-mute">
          {isDocker
            ? "Docker machines share this computer's clock, so a fixed lab time needs a VM lab."
            : "Logs show this time, so the timeline matches the briefing."}
        </p>
      </Card>

      <Card title="Run">
        <div className="grid gap-3">
          <div className="grid gap-1.5">
            <Label id="speed-l">Speed</Label>
            <Segmented aria-label="Speed" value={speed} onChange={setSpeed} options={SPEEDS.map((s) => ({ value: s.value, label: s.label }))} />
            {chosen && <p className="text-xs text-ink-mute">{durationAt(chosen.duration_seconds, speedChoice)}</p>}
          </div>
          <SwitchRow label="Pause on failed step" hint="Hold the run there until you retry the step or move on." checked={pauseOnFail} onCheckedChange={setPauseOnFail} />
        </div>
      </Card>

      <div className="flex items-center gap-3">
        <Button disabled={!canStart} loading={start.isPending} loadingLabel="Starting" onClick={() => start.mutate()}>
          <Play aria-hidden="true" /> Start scenario
        </Button>
        {!labRunning && <span className="text-xs text-ink-mute">Start the lab to run a scenario.</span>}
      </div>
    </div>
  );
}
