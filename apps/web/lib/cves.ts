import type { CveCoverage, CveCoverageKind } from "@/lib/api/client";

export type SeverityKey = "critical" | "high" | "medium" | "low";
export type CveTab = "all" | "curated" | "stubs" | "pinned";

export const COVERAGE_LABEL: Record<CveCoverageKind, string> = {
  real: "Real",
  equivalent: "Equivalent",
  evidence: "Evidence only",
  notes: "Notes only",
  none: "Not covered",
};

export function severityOf(score: number | null | undefined): SeverityKey | null {
  if (score === null || score === undefined) return null;
  return score >= 9 ? "critical" : score >= 7 ? "high" : score >= 4 ? "medium" : "low";
}

export const SEVERITY_LABEL: Record<SeverityKey, string> = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };

export interface CveFilters {
  query: string;
  tab: CveTab;
  severity: SeverityKey | null;
}

export const NO_CVE_FILTERS: CveFilters = { query: "", tab: "all", severity: null };

/** A CVE that has some pack behind it, as opposed to a note in the README only. */
export const hasPack = (c: CveCoverage): boolean => c.coverage !== "none";

export function filterCves(
  rows: CveCoverage[],
  f: CveFilters,
  scores: Record<string, number | null | undefined>,
  pinned: ReadonlySet<string>,
): CveCoverage[] {
  const q = f.query.trim().toLowerCase();
  return rows.filter((c) => {
    if (f.tab === "curated" && !hasPack(c)) return false;
    if (f.tab === "stubs" && hasPack(c)) return false;
    if (f.tab === "pinned" && !pinned.has(c.cve_id)) return false;
    if (f.severity && severityOf(scores[c.cve_id]) !== f.severity) return false;
    if (!q) return true;
    return c.cve_id.toLowerCase().includes(q) || c.title.toLowerCase().includes(q) || c.packs.some((p) => p.id.includes(q));
  });
}

/** The sentences of a pack's description, as the steps "How LabForge builds it" lists. */
export function buildSteps(description: string): string[] {
  return description
    .split(/(?<=\.)\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

/** "cpe:2.3:a:openssl:openssl:1.0.1" becomes "openssl openssl". Repeats are dropped. */
export function productNames(cpes: string[]): string[] {
  const out = new Set<string>();
  for (const c of cpes) {
    const parts = c.split(":");
    if (parts.length < 5) {
      out.add(c);
      continue;
    }
    const [vendor, product] = [parts[3]!, parts[4]!];
    out.add(vendor === product ? product : `${vendor} ${product}`.replace(/_/g, " "));
  }
  return Array.from(out);
}
