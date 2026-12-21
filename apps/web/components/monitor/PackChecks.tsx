"use client";

/**
 * Monitor "Checks" tab: the Vulnerability Packs each machine runs and whether their
 * post-build checks pass. Checks are read-only (versions, config lines, listening ports):
 * they prove the lab is in the state the packs promise, without exploiting anything.
 * They run once on their own when a running lab has no results yet; "Run all checks" re-runs.
 */

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";

import { FidelityBadge } from "@/components/panels/NodePacksPanel";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { CodeBlock } from "@/components/ui/code-block";
import { KeyValue } from "@/components/ui/kv";
import { Sheet, SheetBody, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { StatusBadge } from "@/components/ui/status-badge";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type LabPackRow, type LabPacks, type PackCheckResult } from "@/lib/api/client";
import { clock, formatMs, health, rowsFor, tally, triesText, type CheckRow, type CheckState } from "@/lib/pack-checks";
import { cn } from "@/lib/utils/cn";

const STATE_BADGE: Record<CheckState, { state: string; label: string }> = {
  passing: { state: "succeeded", label: "Passing" },
  failing: { state: "failed", label: "Failing" },
  never: { state: "queued", label: "Never run" },
  running: { state: "building", label: "Running" },
  blocked: { state: "stopped", label: "Not run" },
};

interface Detail {
  host: string;
  pack: LabPackRow;
  row: CheckRow;
}

export function PackChecks({
  labId,
  labStatus,
  stoppedHosts = [],
}: {
  labId: number;
  labStatus: string | undefined;
  /** Machines that are not running right now: their checks cannot run. */
  stoppedHosts?: string[];
}): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery<LabPacks>({ queryKey: ["lab-packs", labId], queryFn: () => api.labPacks(labId), staleTime: 30_000 });
  const [pending, setPending] = React.useState<{ hosts: string[] | null; only?: string } | null>(null);
  const [detail, setDetail] = React.useState<Detail | null>(null);
  const run = useMutation<Awaited<ReturnType<typeof api.runLabVerify>>, ApiError, { hosts?: string[]; only?: { pack: string; check: string } }>({
    mutationFn: ({ hosts, only }) => api.runLabVerify(labId, hosts, only),
    onMutate: (v) => setPending({ hosts: v.hosts ?? null, only: v.only?.check }),
    onSuccess: (verify) => qc.setQueryData<LabPacks>(["lab-packs", labId], (old) => (old ? { ...old, verify } : old)),
    onError: (e) => notify.error("Could not run the checks", { description: e.detail }),
    onSettled: () => setPending(null),
  });

  const labRunning = labStatus === "running" || labStatus === "partial";
  const packs = React.useMemo(() => q.data?.packs ?? {}, [q.data]);
  const machines = q.data?.machines ?? {};
  const hosts = Object.keys(packs).sort();
  const verify = q.data?.verify ?? null;
  const stopped = new Set(stoppedHosts);

  // First visit to a running lab with packs and no results: run the checks once.
  const autoRan = React.useRef(false);
  React.useEffect(() => {
    if (autoRan.current || !labRunning || !q.isSuccess || verify || hosts.length === 0) return;
    autoRan.current = true;
    run.mutate({});
  }, [labRunning, q.isSuccess, verify, hosts.length, run]);

  if (q.isLoading) return <div className="p-6 text-[13px] text-ink-mute">Loading packs…</div>;
  if (hosts.length === 0) {
    return (
      <div className="p-6 text-[13px] text-ink-mute">
        No machine in this lab runs a Vulnerability Pack. Add one from a machine&apos;s Packs tab on the canvas.
      </div>
    );
  }

  const isRunning = (host: string, check?: string): boolean =>
    run.isPending && !!pending && (pending.hosts === null || pending.hosts.includes(host)) && (!pending.only || pending.only === check);
  const blocked = (host: string): boolean => !labRunning || stopped.has(host) || !!machines[host]?.windows;

  // Everything the tab can show, as rows, so the summary and the cards agree.
  const cards = hosts.flatMap((host) =>
    (packs[host] ?? []).map((pack) => {
      const windows = !!machines[host]?.windows;
      const rows = windows ? [] : rowsFor(pack, verify, host, { running: false, blocked: false }).map<CheckRow>((r) => ({
        ...r,
        state: isRunning(host, r.name) ? "running" : r.state,
      }));
      return { host, pack, rows, windows };
    }),
  );
  const all = cards.flatMap((c) => c.rows);
  const runnable = cards.filter((c) => !c.windows && !(stopped.has(c.host) || !labRunning)).flatMap((c) => c.rows);
  const t = tally(all);
  const failing = all.filter((r) => r.state === "failing").length;
  const ran = !!verify && all.some((r) => r.result);
  const state = health({ running: run.isPending && !pending?.only && pending?.hosts === null, ran, failing });
  const stoppedWithChecks = hosts.filter((h) => stopped.has(h) && cards.some((c) => c.host === h && c.rows.length > 0));
  const lastRun = clock(verify?.ran_at);

  const summary = !ran
    ? run.isPending
      ? `Running ${runnable.length} checks…`
      : "Checks have not run yet"
    : stoppedWithChecks.length > 0
      ? `${runnable.length} of ${t.total} can run · last run ${lastRun}`
      : `${t.passing} of ${t.total} passing · last run ${lastRun}`;

  return (
    <div className="space-y-4 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <div className="mr-auto">
          <h3 className="text-[15px] font-semibold">Pack checks</h3>
          <p className="text-xs text-ink-mute" role="status">
            {run.isPending && pending?.hosts === null ? `Running ${runnable.length} checks…` : summary}
          </p>
        </div>
        {state === "healthy" && <StatusBadge state="succeeded" label="Healthy" />}
        {state === "partial" && <StatusBadge state="partial" label="Partial" />}
        {state === "checking" && <StatusBadge state="building" label="Checking" />}
        <Button disabled={!labRunning || run.isPending} loading={run.isPending && pending?.hosts === null} loadingLabel="Running" onClick={() => run.mutate({})}>
          <Play aria-hidden="true" /> Run all checks
        </Button>
      </div>

      {!labRunning && <Callout tone="info">The lab is {labStatus ?? "not running"}. Start it to run the checks.</Callout>}
      {labRunning &&
        stoppedWithChecks.map((h) => (
          <Callout
            key={h}
            tone="warn"
            title={`Machine ${h} is stopped`}
            action={
              <Button
                size="sm"
                variant="secondary"
                onClick={() =>
                  void api
                    .startNode(labId, h)
                    .then(() => notify.success(`Starting ${h}`))
                    .catch((e: ApiError) => notify.error(`Could not start ${h}`, { description: e.detail }))
                }
              >
                Start {h}
              </Button>
            }
          >
            Checks for {h} can&apos;t run. Start the machine, then run its checks again.
          </Callout>
        ))}

      {cards.map(({ host, pack, rows, windows }) => {
        const tl = tally(rows);
        const down = blocked(host);
        return (
          <section key={`${host}-${pack.pack_id}`} className="rounded-xl border border-line bg-elev" aria-label={`${host} ${pack.pack_id}`}>
            <header className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
              <span className="text-[13px] font-semibold">{host}</span>
              {machines[host]?.ip && <span className="font-mono text-[11px] text-ink-mute">{machines[host]?.ip}</span>}
              <code className="font-mono text-xs text-ink-dim">{pack.pack_id}</code>
              <FidelityBadge fidelity={pack.fidelity} />
              {rows.length > 0 && (
                <span
                  className={cn(
                    "ml-auto inline-flex h-5 items-center rounded-full px-2 text-[11px] font-medium",
                    tl.passing === tl.total ? "bg-[color-mix(in_srgb,var(--ok)_14%,transparent)] text-ok-fg" : "bg-err-t text-err-fg",
                  )}
                >
                  {rows.some((r) => r.result) ? `${tl.passing} of ${tl.total} passing` : `${tl.total} checks`}
                </span>
              )}
            </header>
            {windows ? (
              <p className="px-4 py-3 text-xs text-ink-mute">
                No checks (Windows). Windows packs report through the evidence tab, not through checks.
              </p>
            ) : rows.length === 0 ? (
              <p className="px-4 py-3 text-xs text-ink-mute">
                {pack.provided_by_role ? `This pack is provided by the ${pack.provided_by_role} role, so it adds no checks.` : "This pack has no checks."}
              </p>
            ) : (
              <ul className="m-0 list-none divide-y divide-line p-0">
                {rows.map((r) => {
                  const badge = STATE_BADGE[r.state];
                  return (
                    <li key={r.name} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5">
                      <div className="min-w-0 flex-1 basis-48">
                        <div className="text-[13px]">{r.name}</div>
                        {r.state === "failing" && r.result?.detail && <div className="truncate text-xs text-ink-mute">{r.result.detail}</div>}
                      </div>
                      <StatusBadge state={badge.state} label={badge.label} size="sm" />
                      <span className="w-11 font-mono text-[11px] text-ink-mute">{r.result ? clock(r.result.ran_at ?? verify?.hosts[host]?.ran_at) : "n/a"}</span>
                      <span className="w-12 font-mono text-[11px] text-ink-mute">{r.state === "running" ? "…" : r.result ? formatMs(r.result.ms) : "n/a"}</span>
                      {r.state === "failing" ? (
                        <Button size="sm" variant="ghost" onClick={() => setDetail({ host, pack, row: r })}>
                          Details
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={down || run.isPending}
                          title={down ? (stopped.has(host) ? "Machine is stopped" : undefined) : undefined}
                          onClick={() => run.mutate({ hosts: [host], only: { pack: pack.pack_id, check: r.name } })}
                        >
                          Run
                        </Button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
            {verify?.hosts[host]?.error && <p className="px-4 pb-3 text-xs text-warn">{verify.hosts[host]?.error}</p>}
          </section>
        );
      })}

      <FailureDrawer
        detail={detail}
        labId={labId}
        busy={run.isPending}
        disabled={!!detail && blocked(detail.host)}
        onClose={() => setDetail(null)}
        onRun={(d) => run.mutate({ hosts: [d.host], only: { pack: d.pack.pack_id, check: d.row.name } }, { onSuccess: () => setDetail(null) })}
      />
    </div>
  );
}

/** A failed check: what it saw, when, and how hard it tried. */
function FailureDrawer({
  detail,
  labId,
  busy,
  disabled,
  onClose,
  onRun,
}: {
  detail: Detail | null;
  labId: number;
  busy: boolean;
  disabled: boolean;
  onClose: () => void;
  onRun: (d: Detail) => void;
}): React.ReactElement {
  const r: PackCheckResult | undefined = detail?.row.result;
  return (
    <Sheet open={!!detail} onOpenChange={(o) => !o && onClose()}>
      <SheetContent aria-describedby={undefined}>
        {detail && r && (
          <>
            <SheetHeader>
              <SheetTitle>{detail.row.name}</SheetTitle>
              <SheetDescription className="font-mono">
                {detail.host} · {detail.pack.pack_id}
              </SheetDescription>
            </SheetHeader>
            <SheetBody className="space-y-5 py-4">
              <KeyValue
                items={[
                  { label: "Result", value: r.status === "ok" ? "Passing" : "Failing" },
                  { label: "Last run", value: r.ms != null ? `${clock(r.ran_at)}, took ${formatMs(r.ms)}` : clock(r.ran_at) },
                  { label: "Tried", value: triesText(r.tries) },
                ]}
              />
              <section aria-labelledby="what-h">
                <h3 id="what-h" className="mb-2 text-xs font-semibold">
                  What happened
                </h3>
                <CodeBlock text={r.detail || "The check reported no output."} lang="Output">
                  {r.detail || "The check reported no output."}
                </CodeBlock>
              </section>
            </SheetBody>
            <SheetFooter>
              <Button asChild variant="ghost">
                <Link href={`/monitor/${labId}`}>Open {detail.host}</Link>
              </Button>
              <Button disabled={disabled || busy} onClick={() => onRun(detail)}>
                Run this check
              </Button>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
