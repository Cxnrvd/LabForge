"use client";

/** Settings, Storage: what LabForge keeps on this computer (cache manager), and removing what is not needed. */

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Checkbox } from "@/components/ui/checkbox";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { DataTable, Td, Th } from "@/components/ui/table";
import { notify } from "@/components/ui/toaster";
import type { ApiError } from "@/lib/api/client";
import { hub, type StorageItem } from "@/lib/api/hub";
import { daysAgo, fmtSize, unusedFor } from "@/lib/settings/hub-format";

const COLOR: Record<string, string> = {
  boxes: "var(--info)",
  docker: "var(--teal)",
  labs: "var(--warn)",
  evidence: "var(--pink)",
  mirror: "var(--ink-faint)",
};

export default function StoragePage(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["storage"], queryFn: hub.storage });
  const [picked, setPicked] = React.useState<string[]>([]);
  const [unused, setUnused] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false);
  const remove = useMutation({
    mutationFn: (ids: string[]) => hub.removeStorage(ids),
    onSuccess: (r) => {
      setConfirm(false);
      setPicked([]);
      void qc.invalidateQueries({ queryKey: ["storage"] });
      void qc.invalidateQueries({ queryKey: ["images"] });
      if (r.failed.length) notify.warning(`${r.removed.length} removed, ${r.failed.length} could not be`, { description: r.failed.map((f) => `${f.id.split(":")[1]}: ${f.error}`).join("; ") });
      else notify.success(`Removed ${r.removed.length} item${r.removed.length === 1 ? "" : "s"}`, { description: `Freed ${fmtSize(r.freed_bytes)}.` });
    },
    onError: (e: ApiError) => {
      setConfirm(false);
      notify.error("Could not remove", { description: e.detail });
    },
  });

  const all = React.useMemo(() => new Map((q.data?.categories ?? []).flatMap((c) => c.items.map((i) => [i.id, i] as const))), [q.data]);
  const chosen = picked.map((id) => all.get(id)).filter((x): x is StorageItem => Boolean(x));
  const freed = chosen.reduce((n, i) => n + i.size_bytes, 0);
  const usedBytes = q.data?.used_bytes ?? 0;
  const hasLabFolder = chosen.some((i) => i.id.startsWith("labs:"));

  const toggleUnused = (on: boolean): void => {
    setUnused(on);
    if (on) {
      const ids = (q.data?.categories ?? [])
        .filter((c) => c.items.some((i) => i.removable))
        .flatMap((c) => c.items.filter((i) => i.removable && unusedFor(i.last_used, i.in_use_by, 30)).map((i) => i.id));
      setPicked(ids);
    } else setPicked([]);
  };

  return (
    <>
      <PageHead title="Storage" description="What LabForge keeps on this computer." />
      {q.isLoading && <Skeleton className="h-40 w-full" />}
      {q.isError && <Callout tone="bad" title="Could not read storage">Check that the API is running, then reload.</Callout>}
      {q.data && (
        <>
          <section className="rounded-lg border border-line bg-elev p-4" aria-labelledby="disk-use">
            <b id="disk-use" className="text-[13px]">
              Disk use: {fmtSize(usedBytes)}{q.data.disk_total_bytes ? ` of ${fmtSize(q.data.disk_total_bytes)}` : ""}
            </b>
            <div role="img" aria-label={`Disk use by category: ${q.data.categories.map((c) => `${c.label} ${fmtSize(c.size_bytes)}`).join(", ")}`}
              className="mt-2 flex h-4 overflow-hidden rounded bg-bg-3">
              {q.data.categories.filter((c) => c.size_bytes > 0).map((c) => (
                <i key={c.id} style={{ width: `${(c.size_bytes / Math.max(usedBytes, 1)) * 100}%`, background: COLOR[c.id] }} />
              ))}
            </div>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
              {q.data.categories.map((c) => (
                <span key={c.id} className="inline-flex items-center gap-1.5">
                  <span aria-hidden="true" className="size-2 rounded-full" style={{ background: COLOR[c.id] }} />
                  {c.label} {fmtSize(c.size_bytes)}
                </span>
              ))}
            </div>
          </section>

          <div className="flex flex-wrap items-center gap-3">
            <Checkbox label="Not used in 30 days" checked={unused} onChange={(e) => toggleUnused(e.target.checked)} />
            <span className="flex-1" />
            <span className="text-xs text-ink-mute" aria-live="polite">
              {picked.length} selected · frees {fmtSize(freed)}
            </span>
            <Button variant="secondary" disabled={picked.length === 0} onClick={() => setConfirm(true)}>
              Remove selected
            </Button>
          </div>

          {q.data.categories.map((c) => (
            <section key={c.id} className="rounded-lg border border-line bg-elev p-4" aria-labelledby={`cat-${c.id}`}>
              <h3 id={`cat-${c.id}`} className="mb-3 text-[13px] font-semibold">{c.label}</h3>
              {c.items.length === 0 ? (
                <p className="text-xs text-ink-mute">Nothing stored here.</p>
              ) : (
                <DataTable>
                  <caption className="sr-only">{c.label}</caption>
                  <thead>
                    <tr>
                      <Th><span className="sr-only">Select</span></Th>
                      <Th>Name</Th>
                      <Th align="right">Size</Th>
                      <Th>Last used</Th>
                      <Th>In use by</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {c.items.map((i) => (
                      <tr key={i.id}>
                        <Td>
                          <Checkbox
                            aria-label={`Select ${i.name}`}
                            disabled={!i.removable}
                            checked={picked.includes(i.id)}
                            onChange={(e) => setPicked((p) => (e.target.checked ? [...p, i.id] : p.filter((x) => x !== i.id)))}
                          />
                        </Td>
                        <Td className="font-mono">{i.name}</Td>
                        <Td className="text-right font-mono">{fmtSize(i.size_bytes)}</Td>
                        <Td>{daysAgo(i.last_used)}</Td>
                        <Td>
                          <div className="flex flex-wrap items-center gap-1">
                            {i.in_use_by.length ? i.in_use_by.map((n) => <Chip key={n}>{n}</Chip>) : <span className="text-xs text-ink-mute">Not in use</span>}
                            {i.manage && (
                              <Link href={i.manage} className="ml-1 text-xs text-info-fg hover:underline">
                                {i.manage.startsWith("/settings") ? "Manage" : "Open"}
                              </Link>
                            )}
                          </div>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
              )}
            </section>
          ))}
        </>
      )}
      <Dialog open={confirm} onOpenChange={setConfirm}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Remove {chosen.length} item{chosen.length === 1 ? "" : "s"}?</DialogTitle>
            <DialogDescription>
              This frees {fmtSize(freed)}. Boxes and images are downloaded again the next time a lab needs them.
              {hasLabFolder && " A lab folder that belongs to no lab cannot be brought back."}
            </DialogDescription>
          </DialogHeader>
          <ul className="ml-4 list-disc text-xs">
            {chosen.map((i) => (
              <li key={i.id} className="font-mono">{i.name} ({fmtSize(i.size_bytes)})</li>
            ))}
          </ul>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
            <Button loading={remove.isPending} onClick={() => remove.mutate(picked)}>
              Remove {chosen.length} item{chosen.length === 1 ? "" : "s"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
