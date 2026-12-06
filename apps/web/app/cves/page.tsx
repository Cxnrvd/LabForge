"use client";

/**
 * CVE Library: search, severity chips, result table and a detail panel with Pin to node.
 * The API has no exploit flag or CVSS vector, so there is no exploit filter. Pins stay in
 * this browser (localStorage) and feed the node badges on the canvas.
 *
 * Backend endpoints:
 *   GET /api/v1/cves/search?q=…&limit=…  → CVEEntry[]
 *   GET /api/v1/cves/{id}                → CVEEntry
 *   GET /api/v1/cves/curated             → CuratedCve[] (lib/api/client.ts)
 *   GET /api/v1/cves/{id}/script         → CveScript — the real curated script, or the honest
 *                                           stub/notes-only one, never a fabricated guess.
 *
 * The curated list is fetched once via useCuratedCves() (lib/api/hooks.ts) — the same hook
 * NodeCvePopover and CuratedCveGrid use — rather than this page rolling its own fetch, which is
 * what let it drift out of sync with the endpoint's shape before.
 *
 * Deep-link support: `?q=CVE-YYYY-NNNNN` pre-fills the search input AND
 * relaxes severity/score filters so the linked CVE is never hidden.
 */

import * as React from "react";
import { useSearchParams } from "next/navigation";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { toast } from "sonner";

import Link from "next/link";

import { api } from "@/lib/api/client";
import { useCuratedCves } from "@/lib/api/hooks";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useTopologyStore } from "@/lib/store/topology-store";
import { PageToolbars } from "@/components/dashboard/AppShell";
import { Search, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tile } from "@/components/ui/tile";
import { cn } from "@/lib/utils/cn";
import type { CVEEntry } from "@labforge/schema";

/**
 * NOTE on Suspense: ``useSearchParams`` in Next 15 must live under a
 * ``<Suspense>`` boundary or the framework throws during client hydration.
 * The default export wraps the real page in a Suspense fallback so the
 * "Error" toast at the bottom-left of the shell doesn't fire on first
 * mount.
 */

/* -------------------------------------------------------------- *
 * Constants & helpers                                            *
 * -------------------------------------------------------------- */

// "log4j" instead of "samba remote code execution" — Log4Shell is the most
// commonly demoed CVE in the bundled lab templates, and the curated map at
// /api/v1/cves/curated includes CVE-2021-44228, so the All/Curated tabs will
// both surface results immediately on first mount.
const DEFAULT_QUERY = "log4j";
const CVE_ID_RE = /^cve-\d{4}-\d{4,7}$/i;
const PINNED_KEY = "labforge.pinned-cves";
const PINNED_MAP_KEY = "labforge.pinned-cve-nodes";

type SeverityKey = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW";
type TabKey = "all" | "curated" | "stubs" | "pinned";

interface PinnedNodeMap {
  [cveId: string]: string;
}

function severityLabel(entry: CVEEntry): SeverityKey {
  const s = entry.severity;
  if (s === "NONE") return "LOW";
  return s as SeverityKey;
}

function severityFromScore(score: number | null | undefined): SeverityKey {
  const v = score ?? 0;
  if (v >= 9) return "CRITICAL";
  if (v >= 7) return "HIGH";
  if (v >= 4) return "MEDIUM";
  return "LOW";
}

function shortTitle(entry: CVEEntry): string {
  const desc = (entry.description ?? "").trim();
  if (!desc) return entry.id;
  const stop = desc.search(/[.!?]\s/);
  const cut = stop > 0 ? stop : Math.min(70, desc.length);
  const head = desc.slice(0, cut).trim();
  return head.length > 80 ? `${head.slice(0, 77)}…` : head;
}

function shortDescription(entry: CVEEntry): string {
  const desc = (entry.description ?? "").trim();
  if (desc.length <= 140) return desc;
  return `${desc.slice(0, 137)}…`;
}

/** Inline bash highlighter — lines beginning with `#` -> .c, known keywords
 *  -> .k, single-quoted strings -> .s. Returns a flat array of tokens. */
function highlightBash(source: string): React.ReactNode[] {
  const KEYWORDS = new Set([
    "apt-get",
    "apt",
    "curl",
    "wget",
    "systemctl",
    "service",
    "tar",
    "chmod",
    "chown",
    "mkdir",
    "echo",
    "cat",
    "sudo",
    "bash",
    "sh",
    "yum",
    "dnf",
    "pip",
    "pip3",
    "git",
    "docker",
    "java",
    "python",
    "python3",
  ]);
  const lines = source.split("\n");
  const out: React.ReactNode[] = [];
  lines.forEach((line, idx) => {
    if (line.trimStart().startsWith("#")) {
      out.push(
        <span key={`l-${idx}`} className="c">
          {line}
        </span>,
      );
    } else {
      // Tokenise on single-quoted/double-quoted strings + whitespace.
      const tokens = line.split(/('[^']*'|"[^"]*"|\s+)/);
      tokens.forEach((tok, ti) => {
        if (!tok) return;
        if (
          (tok.startsWith("'") && tok.endsWith("'")) ||
          (tok.startsWith('"') && tok.endsWith('"'))
        ) {
          out.push(
            <span key={`l-${idx}-${ti}`} className="s">
              {tok}
            </span>,
          );
        } else if (KEYWORDS.has(tok)) {
          out.push(
            <span key={`l-${idx}-${ti}`} className="k">
              {tok}
            </span>,
          );
        } else {
          out.push(
            <React.Fragment key={`l-${idx}-${ti}`}>{tok}</React.Fragment>,
          );
        }
      });
    }
    if (idx < lines.length - 1)
      out.push(<React.Fragment key={`nl-${idx}`}>{"\n"}</React.Fragment>);
  });
  return out;
}

function readPinnedSet(): Set<string> {
  if (typeof window === "undefined") return new Set();
  try {
    const raw = window.localStorage.getItem(PINNED_KEY);
    if (!raw) return new Set();
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? new Set(arr.map(String)) : new Set();
  } catch {
    return new Set();
  }
}

function writePinnedSet(set: Set<string>): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(PINNED_KEY, JSON.stringify(Array.from(set)));
  } catch {
    /* ignore quota */
  }
}

function writePinnedNodeMap(map: PinnedNodeMap): void {
  try {
    window.localStorage.setItem(PINNED_MAP_KEY, JSON.stringify(map));
  } catch {
    /* storage blocked, the pin still lands on the node */
  }
}

function readPinnedNodeMap(): PinnedNodeMap {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.localStorage.getItem(PINNED_MAP_KEY);
    return raw ? (JSON.parse(raw) as PinnedNodeMap) : {};
  } catch {
    return {};
  }
}

/* -------------------------------------------------------------- *
 * Page                                                           *
 * -------------------------------------------------------------- */

export default function CvesPage(): React.ReactElement {
  return (
    <React.Suspense
      fallback={
        <div className="p-6 text-sm text-muted-foreground">
          Loading CVE library...
        </div>
      }
    >
      <CvesPageInner />
    </React.Suspense>
  );
}

function CvesPageInner(): React.ReactElement {
  const search = useSearchParams();
  const initialQuery = (search?.get("q") ?? "").trim() || DEFAULT_QUERY;
  const linkedToSingleCve = CVE_ID_RE.test(initialQuery);

  const [rawQuery, setRawQuery] = React.useState(initialQuery);
  const [debouncedQuery, setDebouncedQuery] = React.useState(initialQuery);
  const [activeTab, setActiveTab] = React.useState<TabKey>("all");
  // Deep-linked CVE → start with every severity enabled so it can't be
  // filtered out by the default High/Critical-only checkboxes.
  const [activeSeverities, setActiveSeverities] = React.useState<
    Set<SeverityKey>
  >(() =>
    linkedToSingleCve
      ? new Set<SeverityKey>(["CRITICAL", "HIGH", "MEDIUM", "LOW"])
      : new Set<SeverityKey>(["CRITICAL", "HIGH", "MEDIUM", "LOW"]),
  );
  const [curatedOnly, setCuratedOnly] = React.useState(false);
  const [selectedId, setSelectedId] = React.useState<string | null>(
    linkedToSingleCve ? initialQuery.toUpperCase() : null,
  );
  const [pinnedTick, setPinnedTick] = React.useState(0);

  // 300 ms debounce — fires the NVD search shortly after the user pauses typing.
  React.useEffect(() => {
    const t = window.setTimeout(() => setDebouncedQuery(rawQuery.trim()), 300);
    return () => window.clearTimeout(t);
  }, [rawQuery]);

  // Re-sync if the URL ?q= changes in-place.
  React.useEffect(() => {
    const next = (search?.get("q") ?? "").trim();
    if (next && next !== rawQuery) {
      setRawQuery(next);
      setDebouncedQuery(next);
      if (CVE_ID_RE.test(next)) {
        setSelectedId(next.toUpperCase());
        setActiveSeverities(new Set(["CRITICAL", "HIGH", "MEDIUM", "LOW"]));
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  /* ------- Queries ------- */
  const trimmed = debouncedQuery.trim();
  const searchQ = useQuery<CVEEntry[]>({
    queryKey: ["cves", trimmed],
    queryFn: () => api.searchCves(trimmed, 50),
    enabled: trimmed.length > 0,
    placeholderData: keepPreviousData,
    staleTime: 30_000,
  });

  const curatedQ = useCuratedCves();

  const detailQ = useQuery<CVEEntry>({
    queryKey: ["cve-detail", selectedId],
    queryFn: () => api.getCve(selectedId as string),
    enabled: Boolean(selectedId),
    staleTime: 60_000,
  });

  // Fetch each curated CVE individually so the Curated tab is populated even
  // when the user's free-text search hasn't matched curated NVD entries.
  // The list is small (the bundled curated map ships ~8 entries) so a fan-out
  // here is cheap, and react-query dedupes overlapping keys.
  const curatedIds = React.useMemo<string[]>(
    () => (curatedQ.data ?? []).map((c) => c.cve_id.toUpperCase()),
    [curatedQ.data],
  );
  const curatedDetailsQ = useQuery<CVEEntry[]>({
    queryKey: ["cves-curated-entries", curatedIds.join("|")],
    queryFn: async () => {
      const results = await Promise.allSettled(
        curatedIds.map((id) => api.getCve(id)),
      );
      const out: CVEEntry[] = [];
      for (const r of results) if (r.status === "fulfilled") out.push(r.value);
      return out;
    },
    enabled: curatedIds.length > 0,
    staleTime: 5 * 60_000,
  });

  // Fetch each pinned CVE individually for the Pinned tab.
  const pinnedIds = React.useMemo<string[]>(() => {
    void pinnedTick;
    return Array.from(readPinnedSet()).map((x) => x.toUpperCase());
  }, [pinnedTick]);
  const pinnedDetailsQ = useQuery<CVEEntry[]>({
    queryKey: ["cves-pinned-entries", pinnedIds.join("|")],
    queryFn: async () => {
      const results = await Promise.allSettled(
        pinnedIds.map((id) => api.getCve(id)),
      );
      const out: CVEEntry[] = [];
      for (const r of results) if (r.status === "fulfilled") out.push(r.value);
      return out;
    },
    enabled: pinnedIds.length > 0,
    staleTime: 5 * 60_000,
  });

  // TODO(LabForge): /api/v1/labs latest topology should drive the
  // "Pin to node…" dropdown — for now we render a placeholder button.
  // const labsQ = useQuery<...>({...});

  /* ------- Derived data ------- */
  const allResults = React.useMemo<CVEEntry[]>(
    () => searchQ.data ?? [],
    [searchQ.data],
  );
  const curatedSet = React.useMemo<Set<string>>(
    () => new Set(curatedIds),
    [curatedIds],
  );
  const fullyProvisionedSet = React.useMemo<Set<string>>(
    () =>
      new Set(
        (curatedQ.data ?? [])
          .filter((c) => c.fully_provisioned)
          .map((c) => c.cve_id.toUpperCase()),
      ),
    [curatedQ.data],
  );

  // Re-read pinned set whenever `pinnedTick` bumps.
  const pinnedSet = React.useMemo<Set<string>>(() => {
    void pinnedTick;
    return readPinnedSet();
  }, [pinnedTick]);
  const pinnedNodes = React.useMemo<PinnedNodeMap>(() => {
    void pinnedTick;
    return readPinnedNodeMap();
  }, [pinnedTick]);

  // Merge curated detail entries into All so they always show up even when
  // the search query doesn't surface them on its own.
  const mergedAllResults = React.useMemo<CVEEntry[]>(() => {
    const seen = new Set<string>();
    const out: CVEEntry[] = [];
    const push = (e: CVEEntry): void => {
      const k = e.id.toUpperCase();
      if (seen.has(k)) return;
      seen.add(k);
      out.push(e);
    };
    const q = trimmed.toLowerCase();
    for (const e of curatedDetailsQ.data ?? []) {
      // While searching, curated entries only show when they match, like every other result.
      if (
        !q ||
        e.id.toLowerCase().includes(q) ||
        (e.description ?? "").toLowerCase().includes(q)
      )
        push(e);
    }
    for (const e of allResults) push(e);
    return out;
  }, [allResults, curatedDetailsQ.data, trimmed]);

  const searchTotal = mergedAllResults.length;
  const curatedTotal = curatedSet.size;
  const nonCuratedTotal = Math.max(0, mergedAllResults.length - curatedTotal);
  const pinnedTotal = pinnedSet.size;

  // Use the most-recent `published` timestamp across the merged result set
  // as a proxy for "NVD feed last updated".
  const latestPublished = React.useMemo<string | null>(() => {
    let best: number | null = null;
    let bestRaw: string | null = null;
    for (const e of mergedAllResults) {
      if (!e.published) continue;
      const t = new Date(e.published).getTime();
      if (!Number.isFinite(t)) continue;
      if (best === null || t > best) {
        best = t;
        bestRaw = e.published;
      }
    }
    return bestRaw;
  }, [mergedAllResults]);

  const tabFiltered = React.useMemo(() => {
    switch (activeTab) {
      case "curated": {
        // Prefer the dedicated curated fetch (always populated); fall back
        // to filtering the search hits when the curated fetch is still in
        // flight.
        const fromCurated = curatedDetailsQ.data ?? [];
        if (fromCurated.length > 0) return fromCurated;
        return mergedAllResults.filter((c) =>
          curatedSet.has(c.id.toUpperCase()),
        );
      }
      case "stubs":
        return mergedAllResults.filter(
          (c) => !curatedSet.has(c.id.toUpperCase()),
        );
      case "pinned": {
        const fromPinned = pinnedDetailsQ.data ?? [];
        if (fromPinned.length > 0) return fromPinned;
        return mergedAllResults.filter((c) =>
          pinnedSet.has(c.id.toUpperCase()),
        );
      }
      default:
        return mergedAllResults;
    }
  }, [
    activeTab,
    mergedAllResults,
    curatedSet,
    pinnedSet,
    curatedDetailsQ.data,
    pinnedDetailsQ.data,
  ]);

  const filtered = React.useMemo(() => {
    return tabFiltered.filter((entry) => {
      const sev = severityFromScore(entry.cvss_score);
      if (!activeSeverities.has(sev)) return false;
      if (curatedOnly && !curatedSet.has(entry.id.toUpperCase())) return false;
      return true;
    });
  }, [tabFiltered, activeSeverities, curatedOnly, curatedSet]);

  // Severity counts (rail) derived from the unfiltered tab-relevant data.
  const severityCounts = React.useMemo(() => {
    const c = { CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0 };
    for (const entry of mergedAllResults) {
      c[severityFromScore(entry.cvss_score)] += 1;
    }
    return c;
  }, [mergedAllResults]);

  // Auto-select the deep-linked CVE row once results land.
  React.useEffect(() => {
    if (!selectedId && filtered.length > 0 && linkedToSingleCve) {
      setSelectedId(filtered[0]?.id ?? null);
    }
  }, [filtered, selectedId, linkedToSingleCve]);

  /* ------- Handlers ------- */
  const toggleSeverity = (key: SeverityKey): void => {
    setActiveSeverities((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };

  const canvasNodes = useTopologyStore((st) => st.nodes);
  const updateNodeConfig = useTopologyStore((st) => st.updateNodeConfig);
  const [pinOpen, setPinOpen] = React.useState(false);
  const pickable = canvasNodes.filter((n) => n.type !== "zone") as Array<{
    id: string;
    data: {
      topologyNode: {
        config: { hostname: string; os: string; cves: string[] };
        label: string;
      };
    };
  }>;

  const handlePinToNode = (): void => {
    if (!selectedId) return;
    setPinOpen(true);
  };

  const pinTo = (nodeId: string): void => {
    if (!selectedId) return;
    const target = pickable.find((n) => n.id === nodeId);
    updateNodeConfig(nodeId, (node) => ({
      ...node,
      config: {
        ...node.config,
        cves: Array.from(new Set([...(node.config.cves ?? []), selectedId])),
      },
    }));
    const next = new Set(pinnedSet);
    next.add(selectedId);
    writePinnedSet(next);
    writePinnedNodeMap({
      ...readPinnedNodeMap(),
      [selectedId]: target?.data.topologyNode.config.hostname ?? nodeId,
    });
    setPinnedTick((n) => n + 1);
    setPinOpen(false);
    toast.success(
      `${selectedId} pinned to ${target?.data.topologyNode.config.hostname ?? "the machine"}`,
      {
        description:
          "It is part of the lab now. Open the canvas to see it on the machine.",
      },
    );
  };

  /* ------- Selected CVE detail ------- */
  const selectedRow = filtered.find((c) => c.id.toUpperCase() === selectedId);
  const detail = detailQ.data ?? selectedRow ?? null;
  const detailCurated = detail
    ? curatedSet.has(detail.id.toUpperCase())
    : false;
  const detailSeverity = detail ? severityFromScore(detail.cvss_score) : "LOW";

  // The real script GET /cves/{id}/script would write into a build, not a guess at what one
  // might look like. Fetched lazily (only once a CVE is selected), and only for an id that looks
  // like a CVE — the endpoint 422s on anything else, which would just be noise while typing.
  const scriptQ = useQuery({
    queryKey: ["cve-script", detail?.id],
    queryFn: () => api.getCveScript(detail!.id),
    enabled: Boolean(detail && CVE_ID_RE.test(detail.id)),
    staleTime: Infinity,
  });
  const provisionerScript =
    scriptQ.data?.script ?? (scriptQ.isLoading ? "# Loading…" : "");

  /* -------------------------------------------------------------- *
   * Render                                                         *
   * -------------------------------------------------------------- */

  const TAB_OPTIONS = [
    { value: "all" as TabKey, label: "All", count: searchTotal },
    { value: "curated" as TabKey, label: "Curated", count: curatedTotal },
    { value: "stubs" as TabKey, label: "Stubs", count: nonCuratedTotal },
    { value: "pinned" as TabKey, label: "Pinned", count: pinnedTotal },
  ];
  const SEV_TONE: Record<SeverityKey, "bad" | "warn" | "neutral" | "ok"> = {
    CRITICAL: "bad",
    HIGH: "warn",
    MEDIUM: "neutral",
    LOW: "ok",
  };
  const scoreTone = (
    score: number | null | undefined,
  ): "bad" | "warn" | "default" =>
    score == null
      ? "default"
      : score >= 9
        ? "bad"
        : score >= 7
          ? "warn"
          : "default";

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="flex min-h-0 flex-1">
        <div className="min-w-0 flex-1 overflow-auto p-6">
          <div className="mb-4">
            <h1 className="text-lg font-semibold">CVEs</h1>
            <p className="text-xs text-muted-foreground">
              Search the NVD, read the detail and pin a CVE to a node. Pinned
              CVEs show as a badge on the canvas and stay in this browser.
            </p>
          </div>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <div className="relative w-full max-w-md">
              <Search
                className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground"
                aria-hidden="true"
              />
              <Input
                className="pl-8"
                placeholder="Search by CVE id, product or keyword"
                aria-label="Search CVEs"
                value={rawQuery}
                onChange={(e) => setRawQuery(e.target.value)}
              />
            </div>
            <Segmented
              aria-label="CVE list"
              value={activeTab}
              onChange={setActiveTab}
              options={TAB_OPTIONS}
            />
          </div>
          <div
            className="mb-4 flex flex-wrap items-center gap-2"
            role="group"
            aria-label="Severity"
          >
            <span className="text-xs text-muted-foreground">Severity</span>
            {(["CRITICAL", "HIGH", "MEDIUM", "LOW"] as SeverityKey[]).map(
              (key) => (
                <Chip
                  key={key}
                  active={activeSeverities.has(key)}
                  onClick={() => toggleSeverity(key)}
                >
                  <span className="capitalize">{key.toLowerCase()}</span>{" "}
                  {severityCounts[key]}
                </Chip>
              ),
            )}
            <Chip
              active={curatedOnly}
              onClick={() => setCuratedOnly((v) => !v)}
            >
              Curated only
            </Chip>
          </div>

          <DataTable>
            <thead>
              <tr>
                <Th>CVE</Th>
                <Th>Title</Th>
                <Th>Severity</Th>
                <Th>Provisioner</Th>
                <Th>Pinned to</Th>
                <Th>Published</Th>
              </tr>
            </thead>
            <tbody>
              {searchQ.isFetching && mergedAllResults.length === 0 && (
                <tr>
                  <Td colSpan={6} className="text-muted-foreground">
                    Searching NVD...
                  </Td>
                </tr>
              )}
              {!searchQ.isFetching &&
                trimmed.length > 0 &&
                mergedAllResults.length === 0 && (
                  <tr>
                    <Td colSpan={6} className="text-muted-foreground">
                      No results from NVD for &ldquo;{trimmed}&rdquo;.
                    </Td>
                  </tr>
                )}
              {!searchQ.isFetching &&
                mergedAllResults.length > 0 &&
                filtered.length === 0 && (
                  <tr>
                    <Td colSpan={6} className="text-muted-foreground">
                      No CVEs match this list and severity filter.
                    </Td>
                  </tr>
                )}
              {filtered.map((entry) => {
                const upper = entry.id.toUpperCase();
                const isCurated = curatedSet.has(upper);
                const isFullyProvisioned = fullyProvisionedSet.has(upper);
                const isSelected = upper === selectedId;
                const sev = severityFromScore(entry.cvss_score);
                const pinnedTo = pinnedNodes[upper];
                return (
                  <tr
                    key={entry.id}
                    onClick={() => setSelectedId(upper)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelectedId(upper);
                      }
                    }}
                    tabIndex={0}
                    className={cn(
                      "cursor-pointer hover:bg-muted/50",
                      isSelected && "bg-muted",
                    )}
                    aria-selected={isSelected}
                  >
                    <Td className="whitespace-nowrap font-mono text-xs">
                      {entry.id}
                    </Td>
                    <Td className="max-w-md">
                      <div className="font-medium">{shortTitle(entry)}</div>
                      <div className="line-clamp-1 text-xs text-muted-foreground">
                        {shortDescription(entry)}
                      </div>
                    </Td>
                    <Td className="whitespace-nowrap">
                      <Badge variant={SEV_TONE[sev]}>
                        {entry.cvss_score?.toFixed(1) ?? "n/a"}{" "}
                        {sev.toLowerCase()}
                      </Badge>
                    </Td>
                    <Td>
                      {isFullyProvisioned ? (
                        <Badge variant="ok">Curated</Badge>
                      ) : isCurated ? (
                        <Badge variant="warn">Notes only</Badge>
                      ) : (
                        <Badge variant="neutral">Stub</Badge>
                      )}
                    </Td>
                    <Td className="text-xs">
                      {pinnedTo ? (
                        <Chip>{pinnedTo}</Chip>
                      ) : pinnedSet.has(upper) ? (
                        <Chip>pinned</Chip>
                      ) : (
                        <span className="text-muted-foreground">none</span>
                      )}
                    </Td>
                    <Td className="whitespace-nowrap font-mono text-xs">
                      {entry.published?.slice(0, 10) ?? "n/a"}
                    </Td>
                  </tr>
                );
              })}
            </tbody>
          </DataTable>
        </div>

        {selectedId && (
          <aside
            className="w-[380px] shrink-0 overflow-y-auto border-l border-border p-5"
            aria-label="CVE detail"
          >
            {!detail ? (
              <p className="text-sm text-muted-foreground">
                Loading {selectedId}...
              </p>
            ) : (
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="font-mono text-sm font-semibold">
                      {detail.id}
                    </h2>
                    <p className="text-xs text-muted-foreground">
                      {scriptQ.data?.fully_provisioned
                        ? "Curated provisioner"
                        : detailCurated
                          ? "Notes only, nothing is set up"
                          : "Stub"}
                    </p>
                  </div>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Close detail"
                    onClick={() => setSelectedId(null)}
                  >
                    <X className="h-4 w-4" aria-hidden="true" />
                  </Button>
                </div>
                <div className="grid grid-cols-2 gap-3">
                  <Tile
                    label="CVSS"
                    value={detail.cvss_score?.toFixed(1) ?? "n/a"}
                    tone={scoreTone(detail.cvss_score)}
                  />
                  <Tile
                    label="Severity"
                    value={
                      <span className="text-lg capitalize">
                        {detailSeverity.toLowerCase()}
                      </span>
                    }
                    hint={
                      detail.published
                        ? `Published ${detail.published.slice(0, 10)}`
                        : undefined
                    }
                  />
                </div>
                <p className="text-sm leading-relaxed">{detail.description}</p>

                <div>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                    Affected
                  </div>
                  {detail.affected_products.length === 0 ? (
                    <span className="text-xs text-muted-foreground">
                      No affected products listed.
                    </span>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {detail.affected_products.slice(0, 8).map((p) => (
                        <Chip
                          key={p}
                          mono
                          title={p}
                          className="max-w-full truncate"
                        >
                          {p}
                        </Chip>
                      ))}
                      {detail.affected_products.length > 8 && (
                        <span className="text-xs text-muted-foreground">
                          and {detail.affected_products.length - 8} more
                        </span>
                      )}
                    </div>
                  )}
                </div>

                <div>
                  <div className="mb-1.5 text-xs font-medium text-muted-foreground">
                    Provisioner script
                  </div>
                  <pre className="max-h-64 overflow-auto rounded-lg border border-border bg-muted/40 p-3 font-mono text-[11px] leading-relaxed">
                    {highlightBash(provisionerScript)}
                  </pre>
                </div>

                <div className="sticky bottom-0 -mx-5 flex gap-2 border-t border-border bg-background px-5 py-3">
                  <Button onClick={handlePinToNode}>Pin CVE to a node</Button>
                  <Button variant="outline" asChild>
                    <a
                      href={`https://nvd.nist.gov/vuln/detail/${detail.id}`}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      NVD page
                    </a>
                  </Button>
                </div>
              </div>
            )}
          </aside>
        )}
      </div>

      <Dialog open={pinOpen} onOpenChange={setPinOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Pin {selectedId} to a machine</DialogTitle>
            <DialogDescription>
              The CVE is added to the machine on your canvas and its provisioner
              script is included when the lab is built.
            </DialogDescription>
          </DialogHeader>
          {pickable.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              The canvas has no machines yet.{" "}
              <Link href="/build" className="underline">
                Open the canvas
              </Link>
              , add a machine, then come back and pin the CVE.
            </p>
          ) : (
            <div className="flex flex-col gap-2">
              {pickable.map((n) => (
                <Button
                  key={n.id}
                  variant="outline"
                  className="justify-between"
                  onClick={() => pinTo(n.id)}
                >
                  <span>{n.data.topologyNode.config.hostname}</span>
                  <span className="text-xs text-muted-foreground">
                    {n.data.topologyNode.config.os.replace(/_/g, " ")}
                  </span>
                </Button>
              ))}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
