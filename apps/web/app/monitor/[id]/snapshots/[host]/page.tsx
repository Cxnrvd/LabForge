"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api, type ApiError, type SnapshotDiff } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

/** Compare two snapshots of one machine: files and accounts that changed. */
export default function SnapshotComparePage(): React.ReactElement {
  const { id, host } = useParams<{ id: string; host: string }>();
  const labId = Number(id);
  const hostname = decodeURIComponent(host);
  const [before, setBefore] = React.useState("");
  const [after, setAfter] = React.useState("current");
  const [tab, setTab] = React.useState<"files" | "users">("files");
  const snaps = useQuery({ queryKey: ["snapshots", labId, hostname], queryFn: () => api.nodeSnapshots(labId, hostname), retry: 0 });
  const names = (snaps.data?.snapshots ?? []).map((s) => s.name);
  React.useEffect(() => { if (!before && names[0]) setBefore(names[0]); }, [before, names]);
  const diff = useQuery<SnapshotDiff, ApiError>({
    queryKey: ["snapshot-diff", labId, hostname, before, after],
    queryFn: () => api.compareSnapshots(labId, hostname, before, after),
    enabled: !!before && !!after && before !== after,
    retry: 0,
  });
  const d = diff.data;
  const exportIoc = () => {
    if (!d) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([d.ioc], { type: "text/plain" }));
    a.download = `${hostname}-${d.before}-to-${d.after}.txt`;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  const rows = (label: string, mark: string, list: string[]) => list.map((p) => (
    <li key={`${mark}${p}`} className="flex gap-2 font-mono text-xs"><span aria-label={label} className={cn("w-4", mark === "+" && "text-green-600", mark === "−" && "text-red-600", mark === "~" && "text-amber-600")}>{mark}</span><span>{p}</span><span className="text-muted-foreground">{label}</span></li>
  ));
  return (
    <main className="mx-auto w-full max-w-[1100px] space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link className="btn sm" href={`/monitor/${id}`}>Back to the lab</Link>
        <h1 className="text-base font-semibold">{hostname}: <span className="font-mono">{before || "…"} → {after}</span></h1>
      </div>
      <div className="flex flex-wrap gap-3">
        <label className="text-xs">Before
          <select className="input mt-1 block" value={before} onChange={(e) => setBefore(e.target.value)}>{names.map((n) => <option key={n}>{n}</option>)}</select>
        </label>
        <label className="text-xs">After
          <select className="input mt-1 block" value={after} onChange={(e) => setAfter(e.target.value)}><option value="current">Now (running machine)</option>{names.map((n) => <option key={n}>{n}</option>)}</select>
        </label>
      </div>
      {snaps.isError && <p role="alert" className="text-sm">Could not list snapshots for {hostname}.</p>}
      {snaps.data && names.length === 0 && <p className="text-sm text-muted-foreground">{hostname} has no snapshots yet. Take one from its menu first.</p>}
      {diff.isFetching && <p role="status" className="text-sm text-muted-foreground">Comparing…</p>}
      {diff.isError && <p role="alert" className="text-sm">{diff.error.detail}</p>}
      {d && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="badge">+{d.summary.added} files</span><span className="badge">{d.summary.modified} modified</span><span className="badge">{d.summary.removed} removed</span><span className="badge">{d.summary.users_added} new users</span>
            <div className="grow" />
            <button type="button" className="btn sm" onClick={exportIoc} disabled={!d.ioc}>Export as IOC list</button>
          </div>
          <div role="tablist" aria-label="What changed" className="flex gap-1">
            {([["files", "Files"], ["users", "Users"]] as const).map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} type="button" className={cn("btn sm", tab === k && "primary")} onClick={() => setTab(k)}>{l}</button>)}
          </div>
          {tab === "files" ? (
            d.summary.added + d.summary.modified + d.summary.removed === 0 ? <p className="text-sm text-muted-foreground">No files changed in the folders checked.</p> :
            <ul className="space-y-1">{rows("added", "+", d.files.added)}{rows("modified", "~", d.files.modified)}{rows("removed", "−", d.files.removed)}</ul>
          ) : (
            d.users.added.length + d.users.removed.length === 0 ? <p className="text-sm text-muted-foreground">No accounts changed.</p> :
            <ul className="space-y-1">{rows("added", "+", d.users.added)}{rows("removed", "−", d.users.removed)}</ul>
          )}
          <p className="text-xs text-muted-foreground">Checks /etc, /home, /root, /opt, /srv, /tmp, /usr/local, /var/www and /var/spool. Services, network and registry are not compared. Docker labs only.</p>
        </>
      )}
    </main>
  );
}
