"use client";

/**
 * "Prove it": run every pack's own checks inside the machines and show one answer, so nobody has to
 * log in and look. The checks only read (version, config, listening port). Nothing is exploited.
 */

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Loader2, ShieldCheck, XCircle } from "lucide-react";

import { Button } from "@/components/ui/button";
import { api, type ApiError, type LabProof } from "@/lib/api/client";

const HEAD: Record<LabProof["verdict"], { text: string; cls: string }> = {
  proven: { text: "Proven", cls: "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400" },
  partly: { text: "Partly proven", cls: "bg-amber-500/15 text-amber-600 dark:text-amber-400" },
  not_proven: { text: "Not proven", cls: "bg-red-500/15 text-red-600 dark:text-red-400" },
  nothing_to_check: { text: "Nothing to check", cls: "bg-muted text-muted-foreground" },
};

type ProofLevel = NonNullable<LabProof["machines"][number]["proof_level"]>;
const PROOF_LEVEL: Record<ProofLevel, { label: string; title: string; className: string }> = {
  port_open: {
    label: "port open",
    title: "The checks only confirm a port is listening, not that the real software is there. Not proof.",
    className: "border-amber-500/40 text-amber-600 dark:text-amber-400",
  },
  version_confirmed: {
    label: "service confirmed",
    title: "The checks confirmed the real service responding as itself (version/config), not just an open port.",
    className: "border-emerald-500/40 text-emerald-600 dark:text-emerald-400",
  },
  exploit_confirmed: {
    label: "exploit confirmed",
    title: "An exploit against the service was confirmed.",
    className: "border-emerald-500/40 text-emerald-600 dark:text-emerald-400",
  },
};

export function ProveItCard({ labId, labStatus }: { labId: number; labStatus: string | undefined }): React.ReactElement | null {
  const run = useMutation<LabProof, ApiError>({ mutationFn: () => api.proveLab(labId) });
  if (labStatus !== "running" && labStatus !== "partial") return null;
  const r = run.data;
  return (
    <section aria-label="Prove it" className="mb-4 rounded-xl border border-border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <ShieldCheck className="h-4 w-4" aria-hidden />
        <h2 className="text-sm font-semibold">Prove this lab</h2>
        {r && <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${HEAD[r.verdict].cls}`}>{HEAD[r.verdict].text}</span>}
        <Button size="sm" variant="outline" className="ml-auto" onClick={() => run.mutate()} disabled={run.isPending}>
          {run.isPending ? <Loader2 className="mr-1 h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden /> : null}
          {r ? "Run again" : "Run the checks"}
        </Button>
      </div>
      {!r && !run.isPending && !run.isError && (
        <p className="mt-1 text-xs text-muted-foreground">Checks every machine for what its packs promise (the right version, the right config, the port listening). It only reads. It can take a few minutes.</p>
      )}
      {run.isError && <p role="alert" className="mt-2 text-xs text-red-600 dark:text-red-400">{run.error.detail}</p>}
      {r && (
        <>
          <p className="mt-2 text-sm">{r.summary}</p>
          <ul className="mt-2 grid gap-1.5">
            {r.machines.map((m) => (
              <li key={m.hostname} className="rounded-lg border border-border px-3 py-2 text-sm">
                <div className="flex items-center gap-2">
                  {m.state === "ok" && m.up ? <CheckCircle2 className="h-4 w-4 text-emerald-500" aria-hidden /> : m.state === "no_packs" && m.up ? <CheckCircle2 className="h-4 w-4 text-muted-foreground" aria-hidden /> : m.state === "unchecked" ? <AlertTriangle className="h-4 w-4 text-amber-500" aria-hidden /> : <XCircle className="h-4 w-4 text-red-500" aria-hidden />}
                  <span className="font-medium">{m.hostname}</span>
                  <span className="text-xs text-muted-foreground">
                    {m.packs.length ? m.packs.join(", ") : "no packs"}
                    {m.checks_total > 0 ? ` · ${m.checks_ok} of ${m.checks_total} checks passed` : ""}
                  </span>
                  {m.state === "ok" && m.up && m.checks_total > 0 && m.proof_level && (
                    <span
                      title={PROOF_LEVEL[m.proof_level].title}
                      className={`rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${PROOF_LEVEL[m.proof_level].className}`}
                    >
                      {PROOF_LEVEL[m.proof_level].label}
                    </span>
                  )}
                  {!m.up && <span className="ml-auto text-xs text-red-600 dark:text-red-400">{m.container_message ?? "not running"}</span>}
                </div>
                {m.failed.map((f) => (
                  <p key={`${f.pack}-${f.check}`} className="mt-1 pl-6 text-xs text-red-600 dark:text-red-400">
                    {f.pack}: {f.check}{f.detail ? ` (${f.detail})` : ""}
                  </p>
                ))}
                {m.error && <p className="mt-1 pl-6 text-xs text-red-600 dark:text-red-400">{m.error}</p>}
              </li>
            ))}
          </ul>
          {r.agents.length > 0 && (
            <p className="mt-2 text-xs text-muted-foreground">
              SIEM agents: {r.agents.map((a) => `${a.name} (${a.status})`).join(", ")}
            </p>
          )}
        </>
      )}
    </section>
  );
}
