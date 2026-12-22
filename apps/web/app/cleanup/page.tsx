"use client";

/**
 * /cleanup: things LabForge left behind (snapshot images, built role images, empty lab folders).
 * Only clearly unused leftovers can be ticked. Containers, networks and volumes are never listed.
 */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type CleanupItem } from "@/lib/api/client";

const KIND: Record<CleanupItem["kind"], string> = { snapshot: "Snapshot", image: "Built image", workspace: "Folder" };

export default function CleanupPage(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["cleanup"], queryFn: api.cleanupList, retry: 0 });
  const [picked, setPicked] = React.useState<Set<string>>(new Set());
  const [confirm, setConfirm] = React.useState(false);
  const items = q.data?.items ?? [];
  const removable = items.filter((i) => i.removable);

  const remove = useMutation<{ removed: string[]; skipped: Array<{ id: string; why: string }> }, ApiError, string[]>({
    mutationFn: api.cleanupRemove,
    onSuccess: (r) => {
      setConfirm(false);
      setPicked(new Set());
      void qc.invalidateQueries({ queryKey: ["cleanup"] });
      void notify.success(`Removed ${r.removed.length} ${r.removed.length === 1 ? "item" : "items"}`, {
        description: r.skipped.length ? `${r.skipped.length} could not be removed: ${r.skipped[0]?.why}` : undefined,
      });
    },
    onError: (e) => void notify.error("Could not remove", { description: e.detail }),
  });

  const toggle = (id: string, on: boolean): void =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const chosen = items.filter((i) => picked.has(i.id));

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto px-6 pb-6 pt-4">
        <PageHead
          title="Clean up"
          description="Snapshot images, built images and empty lab folders that LabForge made. Containers, networks and volumes are never listed here."
          actions={
            <Button variant="destructive" disabled={chosen.length === 0} onClick={() => setConfirm(true)}>
              <Trash2 aria-hidden="true" /> Remove {chosen.length || ""} selected
            </Button>
          }
        />
        {q.isError ? (
          <p role="alert" className="text-sm text-err-fg">Could not load the list. Check that the API is running.</p>
        ) : q.isSuccess && items.length === 0 ? (
          <EmptyState title="Nothing to clean up" description="No leftover images or empty folders were found." />
        ) : (
          <>
            {removable.length > 0 && (
              <div className="mb-2">
                <Checkbox
                  label={`Select all ${removable.length} that can be removed`}
                  checked={removable.every((i) => picked.has(i.id))}
                  onChange={(e) => setPicked(e.target.checked ? new Set(removable.map((i) => i.id)) : new Set())}
                />
              </div>
            )}
            <ul className="list-none divide-y divide-line rounded-xl border border-line bg-elev p-0">
              {items.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                  <Checkbox
                    aria-label={`Select ${i.label}`}
                    disabled={!i.removable}
                    checked={picked.has(i.id)}
                    onChange={(e) => toggle(i.id, e.target.checked)}
                  />
                  <div className="min-w-[14rem] flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <b className="break-all font-mono text-[13px]">{i.label}</b>
                      <Chip>{KIND[i.kind]}</Chip>
                    </div>
                    <p className="text-xs text-ink-dim">{i.detail}</p>
                    {!i.removable && i.why_not && <p className="text-xs text-ink-mute">Kept: {i.why_not}</p>}
                  </div>
                  <span className="text-xs text-ink-dim">{i.size}</span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>

      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Remove {chosen.length} {chosen.length === 1 ? "item" : "items"}?</DialogTitle>
            <DialogDescription>
              These are deleted from this computer and cannot be undone. Images are downloaded or rebuilt the next time a lab needs them. Snapshots cannot be rebuilt.
            </DialogDescription>
          </DialogHeader>
          <ul className="max-h-48 list-disc overflow-auto pl-5 text-xs">
            {chosen.map((i) => <li key={i.id} className="break-all font-mono">{i.label}</li>)}
          </ul>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => remove.mutate(chosen.map((i) => i.id))}>
              Remove
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
