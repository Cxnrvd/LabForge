"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { api, type ScenarioFit, type ScenarioSummary } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

const FIT_STYLE = { ok: "bg-[color-mix(in_srgb,var(--ok)_14%,transparent)] text-ok-fg", missing: "bg-warn-t text-warn-fg", none: "bg-err-t text-err-fg" } as const;

function fitText(l: ScenarioFit): string {
  return l.fit === "ok" ? `Fits: ${(l.hosts ?? []).join(", ")}` : (l.message ?? "Parts cannot be filled");
}

/** Pick the lab to run a scenario in. Each lab says whether the scenario's parts can be filled there. */
export function LabPicker({ scenario, onClose }: { scenario: ScenarioSummary | null; onClose: () => void }): React.ReactElement {
  const router = useRouter();
  const fit = useQuery({ queryKey: ["scenario-fit", scenario?.id], queryFn: () => api.scenarioFit(scenario!.id), enabled: !!scenario });
  const [choice, setChoice] = React.useState<number | null>(null);
  const labs = React.useMemo(() => fit.data?.labs ?? [], [fit.data]);
  React.useEffect(() => {
    if (!labs.length) return;
    setChoice((c) => c ?? labs.find((l) => l.fit === "ok" && l.status === "running")?.id ?? labs.find((l) => l.fit === "ok")?.id ?? null);
  }, [labs]);
  const picked = labs.find((l) => l.id === choice);

  return (
    <Dialog open={!!scenario} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Choose a lab</DialogTitle>
          <DialogDescription>
            Pick the lab to run {scenario?.title} in. LabForge checks that the parts can be filled.
          </DialogDescription>
        </DialogHeader>
        {fit.isPending ? (
          <Skeleton className="h-28" />
        ) : fit.isError ? (
          <p className="text-xs text-err-fg">Could not read your labs. Check that the API is running.</p>
        ) : labs.length === 0 ? (
          <p className="text-[13px] text-ink-mute">You have no labs yet. Build one from the canvas, then come back.</p>
        ) : (
          <ul role="radiogroup" aria-label="Lab" className="m-0 list-none space-y-2 p-0">
            {labs.map((l) => (
              <li key={l.id}>
                <label className={cn("flex cursor-pointer items-start gap-3 rounded-lg border p-3", choice === l.id ? "border-info bg-info-t" : "border-line")}>
                  <input type="radio" name="lab" className="mt-1" checked={choice === l.id} onChange={() => setChoice(l.id)} />
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium">{l.name}</span>
                    <span className="block text-xs text-ink-mute">
                      {l.machines} machines · {l.provider} · {l.status}
                    </span>
                  </span>
                  <span className={cn("inline-flex h-5 shrink-0 items-center rounded px-1.5 text-[11px] font-medium", FIT_STYLE[l.fit])}>{fitText(l)}</span>
                </label>
              </li>
            ))}
          </ul>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            disabled={!picked || picked.fit !== "ok"}
            onClick={() => scenario && picked && router.push(`/monitor/${picked.id}?view=scenario&scenario=${encodeURIComponent(scenario.id)}`)}
          >
            {picked ? `Use in ${picked.name}` : "Use in a lab"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
