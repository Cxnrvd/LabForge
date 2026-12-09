"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { api, type ApiError } from "@/lib/api/client";
import { nodeActions, type NodeAction } from "@/lib/node-actions";

const LABEL: Record<NodeAction, string> = { start: "Start", stop: "Stop", pause: "Pause", resume: "Resume" };
const DONE: Record<NodeAction, string> = { start: "started", stop: "stopped", pause: "paused", resume: "resumed" };

/** Start, stop, pause or resume ONE machine of a lab, leaving the others alone. */
export function NodeControls({
  labId,
  hostname,
  state,
}: {
  labId: number;
  hostname: string;
  state: string;
}): React.ReactElement {
  const qc = useQueryClient();
  const m = useMutation<unknown, ApiError, NodeAction>({
    mutationFn: (action) => {
      if (action === "start") return api.startNode(labId, hostname);
      if (action === "stop") return api.stopNode(labId, hostname);
      if (action === "pause") return api.pauseNode(labId, hostname);
      return api.resumeNode(labId, hostname);
    },
    onSuccess: (_d, action) => {
      toast.success(`${hostname} ${DONE[action]}`);
      void qc.invalidateQueries({ queryKey: ["lab", labId] });
      void qc.invalidateQueries({ queryKey: ["lab-heartbeat", labId] });
    },
    onError: (e, action) => toast.error(`Could not ${action} ${hostname}`, { description: e.detail }),
  });
  return (
    <div className="flex gap-1.5">
      {nodeActions(state).map((a) => (
        <Button key={a} variant="outline" size="sm" disabled={m.isPending} onClick={() => m.mutate(a)}>
          {m.isPending && m.variables === a ? "Working…" : LABEL[a]}
        </Button>
      ))}
    </div>
  );
}
