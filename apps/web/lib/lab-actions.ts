"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, type ApiError } from "@/lib/api/client";

interface LabRef {
  id: number;
  name: string;
  provider: string;
  status?: string;
}

/**
 * Start, stop and retry for a lab. Starting a stopped or failed Docker lab resumes it and keeps its data.
 * Any other provider has to rebuild, which destroys the old lab first, so that path asks before it runs.
 */
export function useLabActions() {
  const qc = useQueryClient();
  const refresh = (id: number): void => {
    void qc.invalidateQueries({ queryKey: ["labs"] });
    void qc.invalidateQueries({ queryKey: ["lab", id] });
    void qc.invalidateQueries({ queryKey: ["build-status", id] });
  };

  const stop = useMutation<unknown, ApiError, LabRef>({
    mutationFn: (l) => api.haltLab(l.id),
    onSuccess: (_d, l) => {
      toast.success(`Stopped ${l.name}`);
      refresh(l.id);
    },
    onError: (e) =>
      toast.error("Could not stop the lab", { description: e.detail }),
  });

  const start = useMutation<unknown, ApiError, LabRef>({
    mutationFn: async (l) => {
      if (
        l.provider === "docker" ||
        l.status === "stopped" ||
        l.status === "paused"
      )
        return api.resumeLab(l.id);
      const ok = window.confirm(
        `Starting ${l.name} again rebuilds it. The current ${l.provider} machines and their data are destroyed first. Continue?`,
      );
      if (!ok) return null;
      return api.buildLab(await api.getLabTopology(l.id), { replace: true });
    },
    onSuccess: (r, l) => {
      if (r === null) return;
      toast.success(`${l.status === "paused" ? "Resuming" : "Starting"} ${l.name}`, {
        description: "Follow it on the Monitor page.",
      });
      refresh(l.id);
    },
    onError: (e) =>
      toast.error("Could not start the lab", { description: e.detail }),
  });

  /** Suspend to disk for a quick resume. Virtual machine labs only. */
  const pause = useMutation<unknown, ApiError, LabRef>({
    mutationFn: (l) => api.pauseLab(l.id),
    onSuccess: (_d, l) => {
      toast.success(`Paused ${l.name}`);
      refresh(l.id);
    },
    onError: (e) =>
      toast.error("Could not pause the lab", { description: e.detail }),
  });

  return { stop, start, pause };
}
