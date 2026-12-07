"use client";

/**
 * /doctor (System check): everything LabForge needs on this machine, with a fix when something is
 * missing. One run asks the API for its health, the Docker and host checks, and the Vagrant check.
 *   GET /api/v1/health, GET /api/v1/build/preflight, GET /api/v1/host/preflight
 */

import { EnableKvmButton } from "@/components/preflight/EnableKvmButton";
import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { StatusBadge } from "@/components/ui/status-badge";
import { Tile } from "@/components/ui/tile";
import {
  buildRows,
  runChecks,
  type RowState,
  type RunResult,
} from "@/lib/system-check";

const TONE: Record<RowState, string> = {
  ok: "ok",
  warn: "warn",
  fail: "failed",
};
const LABEL: Record<RowState, string> = {
  ok: "Passing",
  warn: "Warning",
  fail: "Failing",
};

export default function DoctorPage(): React.JSX.Element {
  const qc = useQueryClient();
  const q = useQuery<RunResult>({
    queryKey: ["system-check"],
    queryFn: () => runChecks(false),
    retry: 0,
    staleTime: 0,
  });

  const rerun = async (): Promise<void> => {
    const fresh = await qc.fetchQuery({
      queryKey: ["system-check"],
      queryFn: () => runChecks(true),
      staleTime: 0,
    });
    qc.setQueryData(["system-check"], fresh);
  };

  const rows = q.data ? buildRows(q.data) : [];
  const count = (s: RowState): number =>
    rows.filter((x) => x.state === s).length;

  const copy = async (text: string): Promise<void> => {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Copied");
    } catch {
      toast.error("Copy failed");
    }
  };

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-4xl">
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="mr-2">
              <h1 className="text-lg font-semibold">System check</h1>
              <p className="text-xs text-muted-foreground">
                Everything LabForge needs on this machine, with a fix when
                something is missing.
              </p>
            </div>
            <Button
              variant="outline"
              className="ml-auto"
              onClick={() => void rerun()}
              disabled={q.isFetching}
            >
              <RefreshCw
                className={q.isFetching ? "h-4 w-4 animate-spin" : "h-4 w-4"}
                aria-hidden="true"
              />{" "}
              Run again
            </Button>
          </div>

          <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Tile
              label="Passing"
              value={count("ok")}
              hint={`of ${rows.length} checks`}
              tone={count("ok") ? "ok" : "default"}
            />
            <Tile
              label="Warnings"
              value={count("warn")}
              hint="labs still work"
              tone={count("warn") ? "warn" : "default"}
            />
            <Tile
              label="Failing"
              value={count("fail")}
              hint="needs a fix"
              tone={count("fail") ? "bad" : "default"}
            />
            <Tile
              label="Last run"
              value={
                <span className="text-lg">
                  {q.data
                    ? new Date(q.data.at).toLocaleTimeString()
                    : q.isFetching
                      ? "Running"
                      : "n/a"}
                </span>
              }
              hint={
                q.data
                  ? `took ${(q.data.tookMs / 1000).toFixed(1)} s`
                  : undefined
              }
            />
          </div>

          {q.isFetching && rows.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Running the checks...
            </p>
          )}

          <ul className="divide-y divide-border rounded-xl border border-border bg-card">
            {rows.map((r) => (
              <li key={r.id} className="flex flex-wrap items-start gap-3 p-4">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-medium">{r.title}</span>
                    <StatusBadge
                      state={TONE[r.state]}
                      label={LABEL[r.state]}
                      size="sm"
                    />
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {r.detail}
                  </p>
                  {r.fix && (
                    <div className="mt-2 flex items-center gap-2">
                      <code className="min-w-0 truncate rounded-md border border-border bg-muted/50 px-2 py-1 font-mono text-xs">
                        {r.fix}
                      </code>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={`Copy fix for ${r.title}`}
                        onClick={() => void copy(r.fix!)}
                      >
                        <Copy className="h-4 w-4" aria-hidden="true" />
                      </Button>
                    </div>
                  )}
                  {r.id === "kvm" && r.state === "fail" && <EnableKvmButton className="mt-2" />}
                  {r.link && (
                    <Link
                      href={r.link.href}
                      className="mt-2 inline-block text-xs underline"
                    >
                      {r.link.label}
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-xs text-muted-foreground">
            VirtualBox, VMware and libvirt are checked for the provider you pick
            on the Launch page.
          </p>
        </div>
      </div>
    </>
  );
}
