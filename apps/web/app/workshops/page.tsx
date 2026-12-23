"use client";

/**
 * /workshops: save the set of labs for one session, check this computer can run them, and download
 * the images ahead of time so nothing is fetched in front of a room.
 */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Plus, ShieldCheck, Trash2 } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type BundledWorkshop, type WorkshopCheck, type WorkshopItem, type WorkshopSummary } from "@/lib/api/client";

function gb(mb: number | null | undefined): string {
  return mb == null ? "unknown" : `${(mb / 1024).toFixed(1)} GB`;
}

function verdict(c: WorkshopCheck): { tone: "ok" | "warn" | "err"; text: string } {
  if (c.has_errors) return { tone: "err", text: "A lab in this set could not be read. Remove it or fix it." };
  if (c.fits_together === false && c.fits_one_at_a_time === false) return { tone: "err", text: "The biggest lab does not fit in memory, even on its own." };
  if (c.disk_ok === false) return { tone: "err", text: "There is not enough free disk space for all of it." };
  if (c.fits_together === false) return { tone: "warn", text: "They fit one at a time, not all together. Stop one lab before starting the next." };
  if (c.fits_together === null) return { tone: "warn", text: "Could not read this computer's memory, so the fit is unknown." };
  return { tone: "ok", text: "All of the labs fit on this computer at the same time." };
}

function CheckView({ id }: { id: string }): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["workshop-check", id], queryFn: () => api.checkWorkshop(id), retry: 0 });
  const warm = useMutation<{ queued: string[] }, ApiError>({
    mutationFn: () => api.warmWorkshop(id),
    onSuccess: (r) => {
      void notify.success(r.queued.length ? `Downloading ${r.queued.length} ${r.queued.length === 1 ? "image" : "images"}` : "Nothing to download");
      void qc.invalidateQueries({ queryKey: ["images"] });
    },
    onError: (e) => void notify.error("Could not start the downloads", { description: e.detail }),
  });
  if (q.isLoading) return <p className="text-sm text-ink-dim">Checking...</p>;
  if (q.isError || !q.data) return <p role="alert" className="text-sm text-err-fg">Could not check this workshop.</p>;
  const c = q.data;
  const v = verdict(c);
  return (
    <div className="space-y-3 text-sm">
      <p role="status" className={v.tone === "ok" ? "font-medium text-ok-fg" : v.tone === "warn" ? "font-medium text-warn-fg" : "font-medium text-err-fg"}>{v.text}</p>
      <dl className="grid grid-cols-[9rem_1fr] gap-y-1 text-xs">
        <dt className="text-ink-dim">Machines</dt><dd>{c.totals.machines}</dd>
        <dt className="text-ink-dim">Memory, all labs</dt><dd>{gb(c.totals.ram_mb)} of {gb(c.host.ram_total_mb)} {c.ram_basis === "docker" ? "that Docker is allowed to use (raise it in Docker Desktop settings)" : "installed (a quarter is kept for the computer)"}</dd>
        <dt className="text-ink-dim">Disk</dt><dd>{c.totals.disk_gb} GB needed, {c.host.disk_free_gb ?? "unknown"} GB free</dd>
        <dt className="text-ink-dim">Still to download</dt><dd>{!c.engine_known ? "Unknown. Docker is not running, so installed images cannot be checked" : c.missing_images.length ? `${c.missing_images.length} images, about ${gb(c.download_mb)}` : "Nothing. Everything is on this computer"}</dd>
      </dl>
      <ul className="list-none space-y-1 p-0">
        {c.labs.map((l) => (
          <li key={`${l.kind}:${l.ref}`} className="flex flex-wrap items-center gap-2 text-xs">
            <b>{l.name}</b>
            {l.error ? <span className="text-err-fg">{l.error}</span> : <span className="text-ink-dim">{l.machines} machines, {gb(l.ram_mb)} memory{l.download_mb ? `, ${gb(l.download_mb)} to download` : ""}</span>}
          </li>
        ))}
      </ul>
      <Button size="sm" disabled={!c.engine_known || c.missing_images.length === 0 || warm.isPending} onClick={() => warm.mutate()}>
        <Download aria-hidden="true" /> Download missing images
      </Button>
    </div>
  );
}

function Editor({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const qc = useQueryClient();
  const templates = useQuery({ queryKey: ["templates"], queryFn: api.listTemplates, enabled: open, retry: 0 });
  const saved = useQuery({ queryKey: ["stored-topologies"], queryFn: api.listStoredTopologies, enabled: open, retry: 0 });
  const [name, setName] = React.useState("");
  const [picked, setPicked] = React.useState<WorkshopItem[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const key = (i: WorkshopItem): string => `${i.kind}:${i.ref}`;
  const has = (i: WorkshopItem): boolean => picked.some((p) => key(p) === key(i));
  const toggle = (i: WorkshopItem): void => setPicked((p) => (has(i) ? p.filter((x) => key(x) !== key(i)) : [...p, i]));
  const save = useMutation<unknown, ApiError>({
    mutationFn: () => api.saveWorkshop({ name, items: picked }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["workshops"] });
      setName("");
      setPicked([]);
      setError(null);
      onClose();
    },
    onError: (e) => setError(e.detail),
  });
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>New workshop</DialogTitle>
          <DialogDescription>Name it and tick the labs you will run in that session.</DialogDescription>
        </DialogHeader>
        <label className="block text-xs font-medium">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} className="mt-1 h-9 w-full rounded-md border border-line bg-bg-1 px-2 text-sm" />
        </label>
        <div className="max-h-64 space-y-3 overflow-auto">
          <fieldset>
            <legend className="mb-1 text-xs font-semibold text-ink-mute">Templates</legend>
            <ul className="list-none space-y-1 p-0">
              {(templates.data ?? []).map((t) => (
                <li key={t.id}><Checkbox label={`${t.name} (${t.node_count} machines)`} checked={has({ kind: "template", ref: t.id })} onChange={() => toggle({ kind: "template", ref: t.id })} /></li>
              ))}
            </ul>
          </fieldset>
          {(saved.data ?? []).length > 0 && (
            <fieldset>
              <legend className="mb-1 text-xs font-semibold text-ink-mute">Your saved labs</legend>
              <ul className="list-none space-y-1 p-0">
                {(saved.data ?? []).map((t) => (
                  <li key={t.slug}><Checkbox label={t.name} checked={has({ kind: "topology", ref: t.slug })} onChange={() => toggle({ kind: "topology", ref: t.slug })} /></li>
                ))}
              </ul>
            </fieldset>
          )}
        </div>
        {error && <p role="alert" className="text-sm text-err-fg">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button disabled={!name.trim() || picked.length === 0 || save.isPending} onClick={() => save.mutate()}>Save workshop</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function WorkshopsPage(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["workshops"], queryFn: api.workshops, retry: 0 });
  const bundled = useQuery({ queryKey: ["workshops", "bundled"], queryFn: api.bundledWorkshops, retry: 0 });
  const [creating, setCreating] = React.useState(false);
  const [checking, setChecking] = React.useState<string | null>(null);
  const [removing, setRemoving] = React.useState<WorkshopSummary | null>(null);
  const remove = useMutation<unknown, ApiError, string>({
    mutationFn: api.deleteWorkshop,
    onSuccess: () => {
      setRemoving(null);
      void qc.invalidateQueries({ queryKey: ["workshops"] });
    },
    onError: (e) => void notify.error("Could not delete", { description: e.detail }),
  });
  const clone = useMutation<unknown, ApiError, string>({
    mutationFn: api.cloneBundledWorkshop,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["workshops"] }),
    onError: (e) => void notify.error("Could not start from a template", { description: e.detail }),
  });
  const list = q.data?.workshops ?? [];
  const starters: BundledWorkshop[] = bundled.data?.bundled ?? [];
  const starterRow = starters.length > 0 && (
    <section aria-label="Start from a template" className="mb-6 rounded-xl border border-line bg-elev p-4">
      <div className="mb-2 flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-semibold">Start from a template</h2>
        <span className="text-xs text-ink-mute">Clone a starter to make an editable workshop.</span>
      </div>
      <ul className="grid list-none gap-2 p-0 sm:grid-cols-2">
        {starters.map((s) => (
          <li key={s.slug} className="flex flex-col gap-2 rounded-md border border-line bg-bg-1 p-3">
            <div className="text-[13px] font-medium">{s.name}</div>
            <p className="line-clamp-3 text-xs text-ink-dim">{s.description}</p>
            <div className="mt-auto flex items-center justify-between pt-1">
              <span className="text-xs text-ink-mute">{s.labs} {s.labs === 1 ? "lab" : "labs"}</span>
              <Button size="sm" variant="outline" disabled={clone.isPending} onClick={() => clone.mutate(s.slug)}>Use</Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto px-6 pb-6 pt-4">
        <PageHead
          title="Workshops"
          description="Save the labs for one session, check this computer can run them, and download the images before you start."
          actions={<Button onClick={() => setCreating(true)}><Plus aria-hidden="true" /> New workshop</Button>}
        />
        {starterRow}
        {q.isError ? (
          <p role="alert" className="text-sm text-err-fg">Could not load the workshops. Check that the API is running.</p>
        ) : q.isSuccess && list.length === 0 ? (
          <EmptyState title="No workshops yet" description="Pick a starter above, or make one from scratch: name it and tick the labs you will run." action={{ label: "New workshop", onClick: () => setCreating(true) }} />
        ) : (
          <ul className="grid list-none gap-3 p-0 lg:grid-cols-2">
            {list.map((w) => (
              <li key={w.id} className="rounded-xl border border-line bg-elev p-4">
                <div className="flex items-start gap-2">
                  <h2 className="flex-1 text-sm font-semibold">{w.name}</h2>
                  <Chip>{w.labs} {w.labs === 1 ? "lab" : "labs"}</Chip>
                </div>
                <div className="mt-3 flex gap-2">
                  <Button size="sm" variant="outline" aria-expanded={checking === w.id} onClick={() => setChecking(checking === w.id ? null : w.id)}>
                    <ShieldCheck aria-hidden="true" /> Check this computer
                  </Button>
                  <Button size="sm" variant="ghost" aria-label={`Delete ${w.name}`} onClick={() => setRemoving(w)}><Trash2 aria-hidden="true" /></Button>
                </div>
                {checking === w.id && <div className="mt-3 border-t border-line pt-3"><CheckView id={w.id} /></div>}
              </li>
            ))}
          </ul>
        )}
      </div>
      <Editor open={creating} onClose={() => setCreating(false)} />
      <Dialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete this workshop?</DialogTitle>
            <DialogDescription>{removing?.name} is removed. The labs themselves are not touched.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button>
            <Button variant="destructive" disabled={remove.isPending} onClick={() => removing && remove.mutate(removing.id)}>Delete</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
