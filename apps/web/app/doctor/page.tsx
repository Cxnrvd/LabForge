"use client";

/**
 * /doctor (System check): everything LabForge needs on this machine, with a fix when something is
 * missing. One run asks the API for its health, the Docker and host checks, and the Vagrant check.
 *   GET /api/v1/health, GET /api/v1/build/preflight, GET /api/v1/host/preflight
 */

import { LocalImagesCard } from "@/components/doctor/LocalImagesCard";
import { ProvidersCard } from "@/components/doctor/ProvidersCard";
import { SelfTestCard } from "@/components/doctor/SelfTestCard";
import { EnableKvmButton } from "@/components/preflight/EnableKvmButton";
import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { CodeBlock } from "@/components/ui/code-block";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tile } from "@/components/ui/tile";
import { api } from "@/lib/api/client";
import {
  buildRows,
  runChecks,
  type Row,
  type RowState,
  type RunResult,
} from "@/lib/system-check";

const TONE = { ok: "ok", warn: "warn", fail: "err" } as const;
const LABEL: Record<RowState, string> = { ok: "Pass", warn: "Warning", fail: "Failing" };

/** A fix that is a command to paste, as opposed to a sentence of advice. */
function isCommand(text: string): boolean {
  return !/[.:] [A-Z]/.test(text) && /^(sudo |brew |docker |pnpm |npm |vagrant |curl |open |lsof |systemctl |apt |apt-get |winget |choco |VBoxManage |kill |modprobe |usermod )/.test(text);
}

function size(bytes: number | null): string {
  if (bytes === null) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(bytes < 10 * 1024 * 1024 ? 1 : 0)} MB`;
}

function ms(v: number | null): string {
  if (v === null) return "No data yet";
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`;
}

export default function DoctorPage(): React.JSX.Element {
  const qc = useQueryClient();
  const [fix, setFix] = React.useState<Row | null>(null);
  const [tracing, setTracing] = React.useState(false);
  const q = useQuery<RunResult>({
    queryKey: ["system-check"],
    queryFn: () => runChecks(false),
    retry: 0,
    staleTime: 0,
  });
  const backend = useQuery({ queryKey: ["doctor-backend"], queryFn: api.doctorBackend, retry: 0, refetchInterval: 5_000 });
  const metrics = useQuery({ queryKey: ["doctor-metrics"], queryFn: api.doctorMetrics, retry: 0, refetchInterval: 10_000 });

  const rerun = async (): Promise<void> => {
    const fresh = await qc.fetchQuery({
      queryKey: ["system-check"],
      queryFn: () => runChecks(true),
      staleTime: 0,
    });
    qc.setQueryData(["system-check"], fresh);
    void qc.invalidateQueries({ queryKey: ["doctor-backend"] });
    void qc.invalidateQueries({ queryKey: ["doctor-metrics"] });
  };

  const rows = q.data ? buildRows(q.data) : [];
  const count = (s: RowState): number => rows.filter((x) => x.state === s).length;
  const at = q.data ? new Date(q.data.at) : null;

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-4xl">
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="mr-2">
              <h1 className="text-lg font-semibold">System check</h1>
              <p className="text-xs text-muted-foreground">What LabForge needs to build and run labs.</p>
            </div>
            <Button className="ml-auto" onClick={() => void rerun()} disabled={q.isFetching}>
              <RefreshCw className={q.isFetching ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden="true" /> Run again
            </Button>
          </div>

          <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile label="Passing" value={count("ok")} hint={`of ${rows.length} checks`} tone={count("ok") ? "ok" : "default"} />
            <Tile label="Warnings" value={count("warn")} hint={count("warn") ? "Labs still work" : ""} tone={count("warn") ? "warn" : "default"} />
            <Tile label="Failing" value={count("fail")} hint={count("fail") ? "Needs a fix" : ""} tone={count("fail") ? "bad" : "default"} />
            <Tile
              label="Last run"
              value={at ? at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }) : q.isFetching ? "Running" : "n/a"}
              hint={at ? at.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : ""}
            />
          </div>

          {q.isFetching && rows.length === 0 && <p className="text-sm text-muted-foreground">Running the checks...</p>}

          <ul className="mb-5 divide-y divide-border rounded-xl border border-border bg-card">
            {rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
                <div className="min-w-[14rem] flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <b className="text-sm">{r.title}</b>
                    <Chip tone={TONE[r.state]}>{LABEL[r.state]}</Chip>
                  </div>
                  <p className="text-xs text-muted-foreground">{r.detail}</p>
                  {r.id === "kvm" && r.state === "fail" && <EnableKvmButton className="mt-2" />}
                  {r.link && (
                    <Link href={r.link.href} className="mt-1 inline-block text-xs underline">
                      {r.link.label}
                    </Link>
                  )}
                </div>
                {r.fix && r.state !== "ok" && (
                  <>
                    <span className="text-xs text-muted-foreground">{isCommand(r.fix) ? "Shows a command to run" : "Shows what to do"}</span>
                    <Button variant="outline" size="sm" onClick={() => setFix(r)} aria-label={`Fix ${r.title}`}>
                      Show the fix
                    </Button>
                  </>
                )}
              </li>
            ))}
          </ul>

          <ProvidersCard />
          <LocalImagesCard />
          <SelfTestCard />

          <div className="grid gap-4 md:grid-cols-2">
            <section aria-labelledby="dr-backend" className="rounded-xl border border-border bg-card p-4">
              <h2 id="dr-backend" className="text-sm font-semibold">Backend</h2>
              {backend.isError ? (
                <p className="mt-2 text-xs text-muted-foreground">The API did not answer.</p>
              ) : (
                <>
                  <dl className="mt-2 grid grid-cols-[6rem_1fr] gap-y-1 text-sm">
                    <dt className="text-muted-foreground">Database</dt>
                    <dd>{backend.data ? [backend.data.database.engine, backend.data.database.version, size(backend.data.database.size_bytes)].filter(Boolean).join(" \u00b7 ") : ""}</dd>
                    <dt className="text-muted-foreground">Builds</dt>
                    <dd>{backend.data ? `${backend.data.builds.running} running, ${backend.data.builds.queued} queued` : ""}</dd>
                  </dl>
                  <div className="mt-2 flex flex-wrap gap-2">
                    {(backend.data?.workers ?? []).map((w) => (
                      <Chip key={w.name}>
                        <span aria-hidden="true" className="size-1.5 rounded-full bg-ok" />
                        {w.name} heartbeat {w.seconds_ago} s ago
                      </Chip>
                    ))}
                  </div>
                </>
              )}
            </section>
            <section aria-labelledby="dr-metrics" className="rounded-xl border border-border bg-card p-4">
              <h2 id="dr-metrics" className="text-sm font-semibold">Metrics</h2>
              {metrics.isError ? (
                <p className="mt-2 text-xs text-muted-foreground">The API did not answer.</p>
              ) : (
                <div className="mt-2 grid grid-cols-2 gap-3">
                  <div>
                    <div className="text-xs text-muted-foreground">API latency</div>
                    <div className="font-mono text-sm">{ms(metrics.data?.latency_median_ms ?? null)}</div>
                  </div>
                  <div>
                    <div className="text-xs text-muted-foreground">Build queue time</div>
                    <div className="font-mono text-sm">{ms(metrics.data?.build_start_ms ?? null)}</div>
                  </div>
                  <div>
                    <div className="text-xs text-muted-foreground">Error rate</div>
                    <div className="font-mono text-sm">
                      {metrics.data?.error_rate == null ? "No data yet" : `${(metrics.data.error_rate * 100).toFixed(1)}%`}
                    </div>
                  </div>
                </div>
              )}
              <div className="mt-3 flex gap-2">
                <Button asChild variant="ghost" size="sm">
                  <a href="/api/v1/metrics" target="_blank" rel="noreferrer">Prometheus endpoint</a>
                </Button>
                <Button variant="ghost" size="sm" onClick={() => setTracing(true)}>Tracing</Button>
              </div>
              <p className="mt-2 text-xs text-muted-foreground">Over the last 15 minutes, kept in memory.</p>
            </section>
          </div>
          <p className="mt-4 text-xs text-muted-foreground">
            VirtualBox, VMware and libvirt are checked for the provider you pick on the Launch page.
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            Leftover images and folders: <Link href="/cleanup" className="underline">Clean up</Link>. Getting ready for a session: <Link href="/workshops" className="underline">Workshops</Link>.
          </p>
        </div>
      </div>

      <Dialog open={fix !== null} onOpenChange={(o) => !o && setFix(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Fix {fix?.title}</DialogTitle>
            <DialogDescription>{fix?.fix && isCommand(fix.fix) ? "Run this command in a terminal, then check again." : "Follow this, then check again."}</DialogDescription>
          </DialogHeader>
          {fix?.fix && (isCommand(fix.fix) ? <CodeBlock text={fix.fix} lang="bash" /> : <p className="text-sm">{fix.fix}</p>)}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setFix(null)}>Close</Button>
            <Button
              onClick={() => {
                setFix(null);
                void rerun();
              }}
            >
              Check again
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={tracing} onOpenChange={setTracing}>
        <DialogContent className="max-w-2xl">
          <DialogHeader>
            <DialogTitle>Tracing</DialogTitle>
            <DialogDescription>The slowest requests in the last 15 minutes. Nothing is sent anywhere.</DialogDescription>
          </DialogHeader>
          {metrics.data && metrics.data.slowest.length > 0 ? (
            <div className="max-h-80 overflow-auto">
              <DataTable aria-label="Slowest requests">
                <thead>
                  <tr><Th>Request</Th><Th>Status</Th><Th align="right">Time</Th></tr>
                </thead>
                <tbody>
                  {metrics.data.slowest.map((t, i) => (
                    <tr key={i}>
                      <Td className="font-mono text-xs">{t.method} {t.path}</Td>
                      <Td className="font-mono text-xs">{t.status}</Td>
                      <Td className="text-right font-mono text-xs">{ms(t.ms)}</Td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No requests recorded yet.</p>
          )}
          <DialogFooter>
            <Button variant="ghost" onClick={() => setTracing(false)}>Close</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
