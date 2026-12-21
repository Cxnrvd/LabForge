"use client";

/** /tabletop: discussion exercises with no lab. Write one, then run it with a team. */

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { TabletopEditor } from "@/components/tabletop/TabletopEditor";
import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type TabletopDraft, type TabletopSummary } from "@/lib/api/client";

const STATUS = { draft: "Not run", running: "Running", finished: "Finished" } as const;

export default function TabletopListPage(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tabletops"], queryFn: api.tabletops, retry: 0 });
  const [creating, setCreating] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [removing, setRemoving] = React.useState<TabletopSummary | null>(null);
  const create = useMutation<unknown, ApiError, TabletopDraft>({
    mutationFn: api.createTabletop,
    onSuccess: () => {
      setCreating(false);
      void qc.invalidateQueries({ queryKey: ["tabletops"] });
    },
    onError: (e) => setError(e.detail),
  });
  const remove = useMutation<unknown, ApiError, string>({
    mutationFn: api.deleteTabletop,
    onSuccess: () => {
      setRemoving(null);
      void qc.invalidateQueries({ queryKey: ["tabletops"] });
    },
    onError: (e) => void notify.error("Could not delete", { description: e.detail }),
  });
  const list = q.data?.tabletops ?? [];
  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto px-6 pb-6 pt-4">
        <PageHead
          title="Tabletop exercises"
          description="A discussion with no lab. You send messages as the story unfolds and write down what the team decides."
          actions={
            <Button onClick={() => { setError(null); setCreating(true); }}>
              <Plus aria-hidden="true" /> New tabletop
            </Button>
          }
        />
        {q.isError ? (
          <p role="alert" className="text-sm text-err-fg">Could not load the exercises. Check that the API is running.</p>
        ) : q.isSuccess && list.length === 0 ? (
          <EmptyState title="No tabletop exercises yet" description="Write the messages you want to send, with the time each one is due, then run it with your team." action={{ label: "New tabletop", onClick: () => setCreating(true) }} />
        ) : (
          <ul className="grid list-none gap-3 p-0 sm:grid-cols-2 lg:grid-cols-3">
            {list.map((t) => (
              <li key={t.id} className="flex flex-col gap-2 rounded-xl border border-line bg-elev p-4">
                <div className="flex items-start gap-2">
                  <h2 className="flex-1 text-sm font-semibold">{t.title}</h2>
                  <Chip>{STATUS[t.status]}</Chip>
                </div>
                {t.description && <p className="text-[13px] text-ink-dim">{t.description}</p>}
                <p className="text-xs text-ink-mute">{t.messages} {t.messages === 1 ? "message" : "messages"}</p>
                <div className="mt-auto flex gap-2 pt-1">
                  <Button asChild size="sm"><Link href={`/tabletop/${t.id}`}>{t.status === "running" ? "Continue" : t.status === "finished" ? "Open notes" : "Open"}</Link></Button>
                  <Button size="sm" variant="ghost" aria-label={`Delete ${t.title}`} onClick={() => setRemoving(t)}>
                    <Trash2 aria-hidden="true" />
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
      <TabletopEditor open={creating} initial={null} busy={create.isPending} error={error} onClose={() => setCreating(false)} onSave={(d) => { setError(null); create.mutate(d); }} />
      <Dialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this exercise?</DialogTitle>
            <DialogDescription>{removing?.title} and its notes are removed from this computer. This cannot be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button>
            <Button variant="destructive" loading={remove.isPending} loadingLabel="Deleting" onClick={() => removing && remove.mutate(removing.id)}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
