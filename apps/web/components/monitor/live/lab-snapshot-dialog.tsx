"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";

const NAME_OK = /^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$/;

/** Snapshot, or go back to a snapshot, on every machine of the lab at once. */
export function LabSnapshotDialog({
  labId,
  mode,
  hosts,
  onClose,
}: {
  labId: number;
  mode: "take" | "restore" | null;
  hosts: string[];
  onClose: () => void;
}): React.ReactElement {
  const qc = useQueryClient();
  const [name, setName] = React.useState("");
  React.useEffect(() => setName(""), [mode]);
  const lists = useQuery({
    queryKey: ["lab-snapshots", labId, hosts.join(",")],
    queryFn: async () => Object.fromEntries(await Promise.all(hosts.map(async (h) => [h, (await api.nodeSnapshots(labId, h)).snapshots.map((s) => s.name)] as const))),
    enabled: !!mode && hosts.length > 0,
    retry: 0,
  });
  // A name can be restored only if every machine has it.
  const common = hosts.length
    ? (lists.data?.[hosts[0] ?? ""] ?? []).filter((n) => hosts.every((h) => lists.data?.[h]?.includes(n)))
    : [];
  const run = useMutation<string[], ApiError, string>({
    mutationFn: async (n) => {
      const done: string[] = [];
      for (const h of hosts) {
        if (mode === "take") await api.takeSnapshot(labId, h, n);
        else await api.restoreSnapshot(labId, h, n);
        done.push(h);
      }
      return done;
    },
    onSuccess: (done, n) => {
      void qc.invalidateQueries({ queryKey: ["snapshots", labId] });
      void qc.invalidateQueries({ queryKey: ["lab-snapshots", labId] });
      notify.success(mode === "take" ? `Saved snapshot ${n} on ${done.length} machines` : `Restored ${done.length} machines to ${n}`);
      onClose();
    },
    onError: (e) => notify.error(mode === "take" ? "Could not snapshot every machine" : "Could not restore every machine", { description: e.detail }),
  });
  const bad = name !== "" && !NAME_OK.test(name);
  const taken = mode === "take" && hosts.some((h) => lists.data?.[h]?.includes(name));
  return (
    <Dialog open={!!mode} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{mode === "take" ? "Snapshot the whole lab" : "Restore the whole lab"}</DialogTitle>
          <DialogDescription>
            {mode === "take"
              ? `Saves ${hosts.length} machine${hosts.length === 1 ? "" : "s"} under one name. Docker labs save files only, not running programs.`
              : "Every machine goes back to the snapshot you pick. Anything since then is lost."}
          </DialogDescription>
        </DialogHeader>
        {mode === "take" ? (
          <div className="grid gap-1.5">
            <Label htmlFor="lab-snap-name">Snapshot name</Label>
            <Input id="lab-snap-name" value={name} placeholder="before-exploit" aria-invalid={bad || taken} onChange={(e) => setName(e.target.value)} />
            {bad && <p role="alert" className="text-xs text-err-fg">Use letters, numbers, dots, dashes and underscores, up to 41 characters.</p>}
            {taken && <p role="alert" className="text-xs text-err-fg">A machine already has a snapshot with that name.</p>}
          </div>
        ) : lists.isLoading ? (
          <p className="text-sm text-ink-dim">Loading snapshots…</p>
        ) : lists.isError ? (
          <p role="alert" className="text-sm text-err-fg">Could not read the snapshots.</p>
        ) : common.length === 0 ? (
          <p className="text-sm text-ink-dim">No snapshot exists on every machine. Use Snapshot first.</p>
        ) : (
          <ul className="grid gap-1.5">
            {common.map((n) => (
              <li key={n} className="flex items-center justify-between rounded-md border border-line bg-bg-1 px-3 py-2">
                <span className="font-mono text-sm">{n}</span>
                <Button size="sm" disabled={run.isPending} onClick={() => run.mutate(n)}>
                  Restore
                </Button>
              </li>
            ))}
          </ul>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            {mode === "take" ? "Cancel" : "Close"}
          </Button>
          {mode === "take" && (
            <Button disabled={!name || bad || taken} loading={run.isPending} loadingLabel="Saving" onClick={() => run.mutate(name)}>
              Save snapshot
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
