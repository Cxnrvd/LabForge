"use client";

import { EnableKvmButton } from "@/components/preflight/EnableKvmButton";
import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { api, type BuildPhasesPayload } from "@/lib/api/client";
import { useLabActions } from "@/lib/lab-actions";
import type { LabConfig } from "@labforge/schema";

interface Props {
  labId: number;
  labName: string;
  provider: string;
  topology: LabConfig | undefined;
  phases: BuildPhasesPayload | undefined;
  exitCode: number | null | undefined;
  /** Newest last. */
  logLines: string[];
}

/** What to do about the failure, when the API knows the error: it puts plain advice after that log line. */
export function BuildAdvice({ logLines }: { logLines: string[] }): React.ReactElement | null {
  const advice = logLines.filter((l) => l.startsWith("LabForge: VMware")).at(-1)?.slice("LabForge: ".length);
  if (!advice) return null;
  return (
    <Callout tone="warn" title="What to do">
      {advice}
      {advice.includes("Settings > Providers") && (
        <Link href="/settings/providers" className="mt-1 block underline">
          Open Settings, Providers
        </Link>
      )}
    </Callout>
  );
}

/** What went wrong in a failed build: the stage, the exit code, the end of the log and a retry. */
export function FailedBuildCard({
  labId,
  labName,
  provider,
  topology,
  phases,
  exitCode,
  logLines,
}: Props): React.ReactElement {
  // Where the build stopped: a machine marked failed, else one the log names as unhealthy,
  // else the first machine that never reached ready.
  const entries = Object.entries(phases?.per_vm ?? {});
  const failedEntry = entries.find(([, p]) => p === "failed");
  const unhealthyName = (() => {
    for (let i = logLines.length - 1; i >= 0; i--) {
      const m = /container\s+(\S+)\s+is unhealthy/i.exec(logLines[i] ?? "");
      if (m?.[1]) return m[1];
    }
    return null;
  })();
  const unhealthyEntry = unhealthyName
    ? entries.find(([host]) => unhealthyName === host || unhealthyName.includes(host))
    : undefined;
  const stuck = failedEntry ?? unhealthyEntry ?? entries.find(([, p]) => p !== "ready");
  const windowsGuests = (topology?.nodes ?? []).filter((n) =>
    String(n.config.os).startsWith("windows"),
  ).length;
  const pre = useQuery({
    queryKey: ["preflight-windows", windowsGuests],
    queryFn: () => api.preflight({ windowsGuests }),
    enabled: windowsGuests > 0,
    retry: 0,
  });
  const kvm = pre.data?.checks.find((c) => (c.id === "kvm" || c.id === "windows_mac") && c.status !== "ok");

  const { start } = useLabActions();
  const tail = logLines.slice(-12);

  return (
    <div className="mb-5 space-y-3 rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <strong className="text-destructive">Build failed</strong>
        <span className="text-muted-foreground">
          {stuck ? (
            <>
              Stopped at{" "}
              <span className="font-mono text-foreground">{stuck[0]}</span>{" "}
              {stuck[1] === "failed" ? (
                <>
                  because it is{" "}
                  <span className="font-mono text-foreground">unhealthy or crashed</span>.
                </>
              ) : (
                <>
                  during{" "}
                  <span className="font-mono text-foreground">{stuck[1]}</span>.
                </>
              )}
            </>
          ) : (
            "No stage data was recorded."
          )}
        </span>
        <span className="text-muted-foreground">
          Exit code{" "}
          <span className="font-mono text-foreground">
            {exitCode != null ? exitCode : "unknown"}
          </span>
        </span>
        <Button
          className="ml-auto"
          size="sm"
          disabled={start.isPending}
          onClick={() => start.mutate({ id: labId, name: labName, provider })}
        >
          {start.isPending ? "Starting" : "Retry start"}
        </Button>
      </div>
      {kvm && (
        <Callout tone="warn" title={kvm.id === "windows_mac" ? kvm.title : "Windows guests need /dev/kvm"}>
          {kvm.detail}
          {kvm.fix ? (
            <code className="mt-1 block font-mono text-xs">{kvm.fix}</code>
          ) : null}
          {kvm.id === "kvm" && kvm.status === "fail" && <EnableKvmButton className="mt-2" />}
        </Callout>
      )}
      <BuildAdvice logLines={logLines} />
      <pre
        className="max-h-56 overflow-auto rounded-lg border border-border bg-background p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap break-words"
        aria-label="End of the build log"
      >
        {tail.length === 0 ? "No log output yet." : tail.join("\n")}
      </pre>
    </div>
  );
}
