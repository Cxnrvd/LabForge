import * as React from "react";

import { SeverityPill } from "@/components/ui/pills";
import { FidelityBadge } from "@/components/ui/status-badge";
import type { CveCoverageKind } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";
import { COVERAGE_LABEL, severityOf, SEVERITY_LABEL } from "@/lib/cves";

/** How far LabForge can build a CVE: a dotted mark for real and equivalent, an outline for the rest. */
export function CoverageMark({ kind, className }: { kind: CveCoverageKind; className?: string }): React.ReactElement {
  if (kind === "real" || kind === "equivalent") return <FidelityBadge fidelity={kind} className={className} />;
  return (
    <span className={cn("inline-flex h-5 items-center whitespace-nowrap rounded-md border border-line-2 px-1.5 text-[11px] text-ink-dim", className)}>
      {COVERAGE_LABEL[kind]}
    </span>
  );
}

/** CVSS score with its band: "7.5 High". Unknown until the NVD record is read. */
export function Score({ score }: { score: number | null | undefined }): React.ReactElement {
  const band = severityOf(score);
  if (score === null || score === undefined || band === null) return <span className="text-ink-faint">Unknown</span>;
  return (
    <span className="inline-flex items-center gap-1.5">
      <SeverityPill score={score} />
      <span className="text-xs text-ink-dim">{SEVERITY_LABEL[band]}</span>
    </span>
  );
}
