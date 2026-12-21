"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { errDetail } from "@/components/monitor/scenario/setup";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { notify } from "@/components/ui/toaster";
import { api, type ScenarioSummary } from "@/lib/api/client";
import { scenarioMeta } from "@/lib/scenario-library";

/** Paste or choose a scenario file. It is checked first; nothing is kept until you import it. */
export function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const qc = useQueryClient();
  const [text, setText] = React.useState("");
  const [checked, setChecked] = React.useState<{ scenario: ScenarioSummary; replaces: boolean } | null>(null);
  const [problem, setProblem] = React.useState<string | null>(null);
  const fileRef = React.useRef<HTMLInputElement>(null);

  const reset = (): void => {
    setText("");
    setChecked(null);
    setProblem(null);
  };
  const check = useMutation({
    mutationFn: (yaml: string) => api.importScenario(yaml, true),
    onSuccess: (r) => {
      setChecked(r);
      setProblem(null);
    },
    onError: (e) => {
      setChecked(null);
      setProblem(errDetail(e));
    },
  });
  const keep = useMutation({
    mutationFn: () => api.importScenario(text, false),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["scenarios"] });
      notify.success(r.replaces ? "Scenario replaced" : "Scenario imported", { description: r.scenario.title });
      reset();
      onClose();
    },
    onError: (e) => setProblem(errDetail(e)),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        if (!o) {
          reset();
          onClose();
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Import a scenario</DialogTitle>
          <DialogDescription>A scenario is a YAML file. LabForge checks it first and keeps nothing until you import it.</DialogDescription>
        </DialogHeader>
        <div className="grid gap-1.5">
          <Label htmlFor="scenario-yaml">Scenario file</Label>
          <textarea
            id="scenario-yaml"
            className="h-48 rounded-md border border-line bg-bg-2 p-2 font-mono text-xs"
            spellCheck={false}
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              setChecked(null);
              setProblem(null);
            }}
          />
          <div>
            <input
              ref={fileRef}
              type="file"
              accept=".yaml,.yml,text/yaml"
              className="sr-only"
              aria-label="Choose a scenario file"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void f.text().then((t) => (setText(t), setChecked(null), setProblem(null)));
                e.target.value = "";
              }}
            />
            <Button variant="secondary" size="sm" onClick={() => fileRef.current?.click()}>
              Choose a file…
            </Button>
          </div>
        </div>
        {problem && (
          <p role="alert" className="whitespace-pre-wrap text-xs text-err-fg">
            {problem}
          </p>
        )}
        {checked && (
          <p role="status" className="text-xs text-ok-fg">
            {checked.scenario.title}: {scenarioMeta(checked.scenario)}.{checked.replaces ? " It replaces the imported scenario with the same id." : ""}
          </p>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          {checked ? (
            <Button loading={keep.isPending} loadingLabel="Importing" onClick={() => keep.mutate()}>
              Import
            </Button>
          ) : (
            <Button variant="secondary" disabled={!text.trim()} loading={check.isPending} loadingLabel="Checking" onClick={() => check.mutate(text)}>
              Check file
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
