"use client";

/**
 * Monitor "Scenario" tab: pick a scenario, see which machine plays which part, run it on its
 * timeline, follow each step, then check answers and open the instructor's debrief.
 * The run itself happens in the API (scenarios/runner.py); this only drives and displays it.
 */

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { Answers } from "@/components/monitor/scenario/answers";
import { Debrief } from "@/components/monitor/scenario/debrief";
import { RunView } from "@/components/monitor/scenario/run-view";
import { ScenarioSetup } from "@/components/monitor/scenario/setup";
import { Button } from "@/components/ui/button";
import { Segmented } from "@/components/ui/segmented";
import { api } from "@/lib/api/client";

type Part = "run" | "answers" | "debrief";

export function ScenarioPanel({
  labId,
  labStatus,
  hostnames,
  provider,
  initialScenario,
}: {
  labId: number;
  labStatus: string | undefined;
  hostnames: string[];
  provider?: string;
  /** A scenario chosen on the library page, selected in the setup. */
  initialScenario?: string;
}): React.ReactElement {
  const qc = useQueryClient();
  const state = useQuery({
    queryKey: ["scenario-state", labId],
    queryFn: () => api.scenarioState(labId),
    refetchInterval: (q) => (["running", "paused"].includes(q.state.data?.run?.status ?? "") ? 1500 : false),
  });
  const run = state.data?.run ?? null;
  const active = run?.status === "running" || run?.status === "paused";
  const labRunning = labStatus === "running" || labStatus === "partial";
  const [part, setPart] = React.useState<Part>("run");
  const [setupOpen, setSetupOpen] = React.useState(false);

  const showSetup = !run || (!active && setupOpen);
  return (
    <div className="space-y-4 p-4">
      {run && (
        <div className="flex flex-wrap items-center gap-3">
          <Segmented
            aria-label="Scenario view"
            value={part}
            onChange={(v) => {
              setPart(v);
              setSetupOpen(false);
            }}
            options={[
              { value: "run", label: "Run" },
              { value: "answers", label: "Answers" },
              { value: "debrief", label: "Debrief" },
            ]}
          />
          {!active && (
            <Button variant="secondary" size="sm" className="ml-auto" onClick={() => setSetupOpen((o) => !o)}>
              {setupOpen ? "Back to the run" : "New run"}
            </Button>
          )}
        </div>
      )}
      {showSetup ? (
        <ScenarioSetup
          labId={labId}
          hostnames={hostnames}
          labRunning={labRunning}
          isDocker={provider === "docker"}
          initialScenario={initialScenario}
          onStarted={(r) => {
            qc.setQueryData(["scenario-state", labId], { run: r });
            setPart("run");
            setSetupOpen(false);
          }}
        />
      ) : run ? (
        part === "run" ? (
          <RunView labId={labId} run={run} />
        ) : part === "answers" ? (
          <Answers key={`${run.scenario_id}-${run.seed}-${run.started_at}`} labId={labId} run={run} />
        ) : (
          <Debrief labId={labId} run={run} />
        )
      ) : null}
    </div>
  );
}
