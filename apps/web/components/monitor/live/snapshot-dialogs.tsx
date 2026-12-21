"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api } from "@/lib/api/client";

const NAME_OK = /^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$/;

/** Name and save a snapshot of one machine. */
export function SnapshotDialog({
  labId,
  hostname,
  busy,
  onClose,
  onTake,
}: {
  labId: number;
  hostname: string | null;
  busy: boolean;
  onClose: () => void;
  onTake: (name: string) => void;
}): React.ReactElement {
  const [name, setName] = React.useState("");
  React.useEffect(() => setName(""), [hostname]);
  const existing = useQuery({
    queryKey: ["snapshots", labId, hostname],
    queryFn: () => api.nodeSnapshots(labId, hostname ?? ""),
    enabled: !!hostname,
    retry: 0,
  });
  const taken = (existing.data?.snapshots ?? []).some((s) => s.name === name);
  const bad = name !== "" && !NAME_OK.test(name);
  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Snapshot {hostname}</DialogTitle>
          <DialogDescription>
            {existing.data && !existing.data.memory
              ? "Saves the machine's files. Programs that are running are not saved."
              : "Saves the machine as it is now, so you can go back to it."}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-1.5">
          <Label htmlFor="snap-name">Snapshot name</Label>
          <Input id="snap-name" value={name} placeholder="before-exploit" aria-invalid={bad || taken} onChange={(e) => setName(e.target.value)} />
          {bad && <p role="alert" className="text-xs text-err-fg">Use letters, numbers, dots, dashes and underscores, up to 41 characters.</p>}
          {taken && <p role="alert" className="text-xs text-err-fg">{hostname} already has a snapshot with that name.</p>}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!name || bad || taken} loading={busy} loadingLabel="Saving" onClick={() => onTake(name)}>
            Save snapshot
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Pick a snapshot to go back to, or delete one. */
export function RestoreDialog({
  labId,
  hostname,
  busy,
  onClose,
  onRestore,
  onDelete,
}: {
  labId: number;
  hostname: string | null;
  busy: boolean;
  onClose: () => void;
  onRestore: (name: string) => void;
  onDelete: (name: string) => void;
}): React.ReactElement {
  const list = useQuery({
    queryKey: ["snapshots", labId, hostname],
    queryFn: () => api.nodeSnapshots(labId, hostname ?? ""),
    enabled: !!hostname,
    retry: 0,
  });
  const rows = list.data?.snapshots ?? [];
  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Restore {hostname}</DialogTitle>
          <DialogDescription>Going back replaces the machine as it is now. Anything since the snapshot is lost.</DialogDescription>
        </DialogHeader>
        {list.isLoading ? (
          <p className="text-sm text-ink-dim">Loading snapshots…</p>
        ) : list.isError ? (
          <p role="alert" className="text-sm text-err-fg">Could not read the snapshots. Is {hostname} built?</p>
        ) : rows.length === 0 ? (
          <p className="text-sm text-ink-dim">No snapshots yet. Use Snapshot to save one.</p>
        ) : (
          <ul className="grid gap-1.5">
            {rows.map((s) => (
              <li key={s.name} className="flex items-center justify-between gap-2 rounded-md border border-line bg-bg-1 px-3 py-2">
                <span className="min-w-0">
                  <span className="block truncate font-mono text-sm text-ink">{s.name}</span>
                  {s.created && <span className="block text-xs text-ink-mute">{s.created}</span>}
                </span>
                <span className="flex shrink-0 gap-1.5">
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => onDelete(s.name)}>
                    Delete
                  </Button>
                  <Button size="sm" disabled={busy} onClick={() => onRestore(s.name)}>
                    Restore
                  </Button>
                </span>
              </li>
            ))}
          </ul>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/** Ask before destroying a machine. */
export function RemoveDialog({
  hostname,
  busy,
  onClose,
  onRemove,
}: {
  hostname: string | null;
  busy: boolean;
  onClose: () => void;
  onRemove: () => void;
}): React.ReactElement {
  return (
    <Dialog open={!!hostname} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Remove {hostname} from the lab?</DialogTitle>
          <DialogDescription>
            This destroys the machine and its snapshots and takes it off the topology. It cannot be undone. The other machines keep running.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="destructive" loading={busy} loadingLabel="Removing" onClick={onRemove}>
            Remove machine
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
