"use client";

import * as React from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";

/**
 * Asks the API to load the KVM kernel modules inside Docker Desktop's VM, then re-runs every
 * readiness check. Only shown next to a failed KVM check; it runs when the user presses it.
 */
export function EnableKvmButton({ className }: { className?: string }): React.ReactElement {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: () => api.enableKvm(),
    onSuccess: (r) => {
      if (r.ok) toast.success("KVM is on in Docker Desktop. Re-checking.");
      else toast.error(r.detail || "Could not load the KVM modules.");
      void qc.invalidateQueries();
    },
    onError: (e: unknown) => toast.error(e instanceof Error ? e.message : "Could not reach the API."),
  });
  return (
    <Button size="sm" variant="outline" className={className} disabled={m.isPending} onClick={() => m.mutate()}>
      {m.isPending ? "Enabling KVM…" : "Try to enable KVM"}
    </Button>
  );
}
