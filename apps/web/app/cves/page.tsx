"use client";

/**
 * /cves: every CVE LabForge knows and how far it can build each one, with a detail drawer.
 * Coverage comes from the pack library and works offline. Scores and descriptions are read
 * from the NVD record when the machine is online; until then a score shows as Unknown.
 */

import * as React from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw, Search, SearchX } from "lucide-react";

import { AddToCanvas } from "@/components/cves/add-to-canvas";
import { CoverageMark, Score } from "@/components/cves/coverage";
import { CveDrawer } from "@/components/cves/cve-drawer";
import { CatalogLoading, PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { InputWithIcon } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { DataTable, Td, Th } from "@/components/ui/table";
import { api, type CveCoverage } from "@/lib/api/client";
import { useCveCoverage } from "@/lib/api/hooks";
import { readPinned } from "@/lib/cve-pins";
import { COVERAGE_LABEL, filterCves, hasPack, NO_CVE_FILTERS, severityOf, SEVERITY_LABEL, type CveFilters, type CveTab, type SeverityKey } from "@/lib/cves";

const CVE_ID_RE = /^cve-\d{4}-\d{4,7}$/i;
const SEVERITIES: SeverityKey[] = ["critical", "high", "medium", "low"];

export default function CvesPage(): React.ReactElement {
  const qc = useQueryClient();
  const coverage = useCveCoverage();
  const [filters, setFilters] = React.useState<CveFilters>(() => ({
    ...NO_CVE_FILTERS,
    query: typeof window === "undefined" ? "" : (new URLSearchParams(window.location.search).get("q") ?? ""),
  }));
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [pinned, setPinned] = React.useState<ReadonlySet<string>>(new Set());
  React.useEffect(() => setPinned(readPinned()), []);

  const query = filters.query.trim();
  // A full CVE id that is not in the library can still be looked up and read.
  const listed = React.useMemo(() => coverage.data ?? [], [coverage.data]);
  const missingId = CVE_ID_RE.test(query) && !listed.some((c) => c.cve_id === query.toUpperCase()) ? query.toUpperCase() : null;
  const lookup = useQuery({
    queryKey: ["cve-detail", missingId],
    queryFn: () => api.getCve(missingId as string),
    enabled: !!missingId,
    retry: false,
    staleTime: 60_000,
  });
  const rows = React.useMemo<CveCoverage[]>(
    () => (missingId && lookup.data ? [...listed, { cve_id: missingId, title: lookup.data.description, coverage: "none", packs: [], templates: [] }] : listed),
    [listed, missingId, lookup.data],
  );

  const entries = useQueries({
    queries: rows.map((c) => ({
      queryKey: ["cve-detail", c.cve_id],
      queryFn: () => api.getCve(c.cve_id),
      staleTime: 60 * 60_000,
      retry: false,
    })),
  });
  const entryOf = React.useMemo(() => new Map(rows.map((c, i) => [c.cve_id, entries[i]] as const)), [rows, entries]);
  const scores = React.useMemo(() => {
    const out: Record<string, number | null | undefined> = {};
    for (const [id, q] of entryOf) out[id] = q?.data?.cvss_score;
    return out;
  }, [entryOf]);

  const scoped = filterCves(rows, { ...filters, severity: null }, scores, pinned);
  const shown = filterCves(rows, filters, scores, pinned);
  const countBy = (s: SeverityKey): number => scoped.filter((c) => severityOf(scores[c.cve_id]) === s).length;
  const set = <K extends keyof CveFilters>(k: K, v: CveFilters[K]): void => setFilters((f) => ({ ...f, [k]: v }));
  const open = rows.find((c) => c.cve_id === openId) ?? null;

  const tabs: { value: CveTab; label: string; count: number }[] = [
    { value: "all", label: "All", count: rows.length },
    { value: "curated", label: "Curated", count: rows.filter(hasPack).length },
    { value: "stubs", label: "Stubs", count: rows.filter((c) => !hasPack(c)).length },
    { value: "pinned", label: "Pinned", count: rows.filter((c) => pinned.has(c.cve_id)).length },
  ];

  return (
    <div className="px-6 pb-6 pt-4">
      <PageHead
        title="CVEs"
        description={coverage.isError ? "Known vulnerabilities and how far LabForge covers each one." : `Known vulnerabilities and how far LabForge covers each one. ${shown.length} shown.`}
        actions={
          <Button
            variant="secondary"
            onClick={() => {
              void qc.invalidateQueries({ queryKey: ["cves-coverage"] });
              void qc.invalidateQueries({ queryKey: ["cve-detail"] });
            }}
          >
            <RefreshCw aria-hidden="true" /> Reload
          </Button>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-3">
        <InputWithIcon
          icon={<Search aria-hidden="true" />}
          className="w-[260px] sm:w-[320px]"
          aria-label="Search CVEs"
          placeholder="Search CVE or product"
          value={filters.query}
          onChange={(e) => set("query", e.target.value)}
        />
        <Segmented value={filters.tab} onChange={(v) => set("tab", v)} options={tabs} aria-label="Show" />
      </div>
      <div role="group" aria-label="Severity" className="mb-3 flex flex-wrap items-center gap-1.5">
        {SEVERITIES.map((s) => {
          const n = countBy(s);
          if (n === 0 && filters.severity !== s) return null;
          return (
            <Chip key={s} active={filters.severity === s} aria-pressed={filters.severity === s} onClick={() => set("severity", filters.severity === s ? null : s)} className="h-[30px] rounded-full px-3 text-xs">
              {SEVERITY_LABEL[s]} <span className="font-mono">{n}</span>
            </Chip>
          );
        })}
      </div>

      <p className="mb-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-ink-mute">
        <span>Coverage:</span>
        <span className="inline-flex items-center gap-1.5">
          <CoverageMark kind="real" /> built from the real release
        </span>
        <span className="inline-flex items-center gap-1.5">
          <CoverageMark kind="equivalent" /> built to behave the same way
        </span>
        <span className="inline-flex items-center gap-1.5">
          <CoverageMark kind="evidence" /> logs and captures
        </span>
        <CoverageMark kind="notes" />
        <CoverageMark kind="none" />
      </p>

      {coverage.isPending ? (
        <CatalogLoading />
      ) : coverage.isError ? (
        <EmptyState title="Couldn't load the CVE list" description="LabForge can't read the pack library. Check that the API is running, then try again." action={{ label: "Retry", onClick: () => void coverage.refetch() }} />
      ) : shown.length === 0 ? (
        <EmptyState
          Icon={SearchX}
          title={filters.tab === "pinned" && !query ? "No CVEs pinned yet" : "No CVEs match your search"}
          description={filters.tab === "pinned" && !query ? "Use Add to canvas on a CVE to pin it to a machine." : "Check the ID, or search a product name such as Apache."}
          action={{ label: "Clear search", onClick: () => setFilters(NO_CVE_FILTERS) }}
        />
      ) : (
        <DataTable>
          <thead>
            <tr>
              <Th>CVE</Th>
              <Th>Description</Th>
              <Th>CVSS</Th>
              <Th>Coverage</Th>
              <Th align="right">Actions</Th>
            </tr>
          </thead>
          <tbody>
            {shown.map((c) => (
              <tr key={c.cve_id}>
                <Td className="whitespace-nowrap">
                  <button type="button" className="font-mono text-[13px] text-info-fg hover:underline" onClick={() => setOpenId(c.cve_id)}>
                    {c.cve_id}
                  </button>
                </Td>
                <Td>{c.title}</Td>
                <Td className="whitespace-nowrap">{entryOf.get(c.cve_id)?.isPending ? <span className="text-ink-faint">…</span> : <Score score={scores[c.cve_id]} />}</Td>
                <Td>
                  <span title={COVERAGE_LABEL[c.coverage]}>
                    <CoverageMark kind={c.coverage} />
                  </span>
                  {c.packs[0] && c.coverage !== "evidence" && c.coverage !== "notes" && <span className="ml-1.5 text-xs text-ink-mute">Pack</span>}
                </Td>
                <Td className="text-right">
                  {c.coverage === "real" || c.coverage === "equivalent" ? (
                    <AddToCanvas cve={c.cve_id} onPinned={() => setPinned(readPinned())} />
                  ) : (
                    <Button variant="ghost" size="sm" onClick={() => setOpenId(c.cve_id)}>
                      Details
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}

      <CveDrawer row={open} entry={open ? entryOf.get(open.cve_id)?.data : undefined} loading={!!open && !!entryOf.get(open.cve_id)?.isPending} onClose={() => setOpenId(null)} />
    </div>
  );
}
