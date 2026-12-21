"use client";

/**
 * /packs: every Vulnerability Pack the API has loaded, as a catalog with a detail drawer.
 * The CVE finder and the artifact mirror stay below it until their own screens are built.
 */

import * as React from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal, PackageSearch, RefreshCw, Search, ShieldAlert } from "lucide-react";

import { CheckDialog } from "@/components/packs/check-dialog";
import { FilterMenu } from "@/components/packs/filter-menu";
import { CveFinder } from "@/components/packs/cve-finder";
import { VulhubImport } from "@/components/packs/vulhub-import";
import { PackCard } from "@/components/packs/pack-card";
import { PackDrawer } from "@/components/packs/pack-drawer";
import { CatalogGrid, CatalogLoading, FilterBar, PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { InputWithIcon } from "@/components/ui/input";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";
import { usePackUsage, usePacks } from "@/lib/api/hooks";
import { TACTICS } from "@/lib/attack";
import { NO_FILTERS, filterPacks, isFiltered, summaryLine, type PackFilters } from "@/lib/packs";

const KIND_LABEL: Record<string, string> = { product: "product", cve: "cve", misconfig: "misconfig", baseline: "baseline", lure: "lure" };

export default function PacksPage(): React.ReactElement {
  const qc = useQueryClient();
  const packs = usePacks();
  const usage = usePackUsage();
  const [filters, setFilters] = React.useState<PackFilters>(NO_FILTERS);
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [importing, setImporting] = React.useState(false);
  const [check, setCheck] = React.useState<{ open: boolean; packId: string | null }>({ open: false, packId: null });

  const reload = useMutation<unknown, ApiError>({
    mutationFn: () => api.reloadPacks(),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["packs"] });
      void qc.invalidateQueries({ queryKey: ["pack-usage"] });
      notify.success("Pack library reloaded");
    },
    onError: (e) => notify.error("Could not reload the pack library", { description: e.detail }),
  });

  const all = React.useMemo(() => packs.data?.packs ?? [], [packs.data]);
  const invalid = Object.entries(packs.data?.invalid ?? {});
  const shown = React.useMemo(() => filterPacks(all, filters), [all, filters]);
  const open = all.find((p) => p.id === openId) ?? null;
  const set = <K extends keyof PackFilters>(k: K, v: PackFilters[K]): void => setFilters((f) => ({ ...f, [k]: v }));
  const kinds = Array.from(new Set(all.map((p) => p.kind)));

  return (
    <div className="px-6 pb-6 pt-4">
      <PageHead
        title="Vulnerability Packs"
        description={
          packs.isError
            ? "Vulnerable and realistic building blocks you can put on a machine."
            : `Vulnerable and realistic building blocks you can put on a machine. ${summaryLine(all)}.`
        }
        actions={
          <>
            <Button variant="secondary" loading={reload.isPending} loadingLabel="Reloading" onClick={() => reload.mutate()}>
              <RefreshCw aria-hidden="true" /> Reload
            </Button>
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="secondary" size="icon" aria-label="More actions">
                  <MoreHorizontal aria-hidden="true" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuItem onSelect={() => setImporting(true)}>Import from Vulhub…</DropdownMenuItem>
                <DropdownMenuItem onSelect={() => setCheck({ open: true, packId: null })}>Check pack library</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </>
        }
      />

      <FilterBar>
        <div className="flex flex-wrap items-center gap-2">
          <InputWithIcon
            icon={<Search aria-hidden="true" />}
            className="w-[260px]"
            aria-label="Search packs"
            placeholder="Search packs, CVEs, products"
            value={filters.query}
            onChange={(e) => set("query", e.target.value)}
          />
          <div role="group" aria-label="Kind" className="flex flex-wrap items-center gap-1.5">
            <Chip active={filters.kind === "all"} onClick={() => set("kind", "all")} className="h-[30px] rounded-full px-3 text-xs" aria-pressed={filters.kind === "all"}>
              All <span className="font-mono">{all.length}</span>
            </Chip>
            {kinds.map((k) => (
              <Chip key={k} active={filters.kind === k} onClick={() => set("kind", k)} className="h-[30px] rounded-full px-3 text-xs" aria-pressed={filters.kind === k}>
                {KIND_LABEL[k] ?? k} <span className="font-mono">{all.filter((p) => p.kind === k).length}</span>
              </Chip>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <FilterMenu
            name="Platform"
            value={filters.platform}
            onChange={(v) => set("platform", v as PackFilters["platform"])}
            options={[
              { value: "any", label: "Any" },
              { value: "docker", label: "Docker" },
              { value: "linux", label: "Linux VM" },
              { value: "windows", label: "Windows VM" },
            ]}
          />
          <FilterMenu
            name="Fidelity"
            value={filters.fidelity}
            onChange={(v) => set("fidelity", v as PackFilters["fidelity"])}
            options={[
              { value: "any", label: "Any" },
              { value: "real", label: "Real" },
              { value: "equivalent", label: "Equivalent" },
              { value: "evidence", label: "Evidence only" },
            ]}
          />
          <FilterMenu
            name="Tactic"
            value={filters.tactic}
            onChange={(v) => set("tactic", v)}
            options={[{ value: "any", label: "Any" }, ...TACTICS.map((t) => ({ value: t.id, label: t.label }))]}
          />
          <FilterMenu
            name="Checks"
            value={filters.hasChecks ? "yes" : "any"}
            onChange={(v) => set("hasChecks", v === "yes")}
            options={[
              { value: "any", label: "Any" },
              { value: "yes", label: "Has checks" },
            ]}
          />
          {isFiltered(filters) && (
            <Button variant="ghost" size="sm" onClick={() => setFilters(NO_FILTERS)}>
              Clear all
            </Button>
          )}
        </div>
      </FilterBar>

      {invalid.length > 0 && (
        <Callout tone="warn" title="Some packs failed to load" className="mb-4">
          <ul className="m-0 list-none space-y-0.5 p-0">
            {invalid.map(([id, err]) => (
              <li key={id}>
                <code>{id}</code>: {err}
              </li>
            ))}
          </ul>
        </Callout>
      )}

      {packs.isPending ? (
        <CatalogLoading />
      ) : packs.isError ? (
        <EmptyState
          Icon={ShieldAlert}
          title="Couldn't load the pack library"
          description="LabForge can't read the packs folder. Check that it exists, then try again."
          action={{ label: "Retry", onClick: () => void packs.refetch() }}
        />
      ) : shown.length === 0 ? (
        <EmptyState
          Icon={PackageSearch}
          title="No packs match these filters"
          description="Try removing a filter, or search for a CVE or product name."
          action={{ label: "Clear filters", onClick: () => setFilters(NO_FILTERS) }}
        />
      ) : (
        <CatalogGrid>
          {shown.map((p) => (
            <PackCard key={p.id} pack={p} usage={usage.data?.usage[p.id]} onOpen={() => setOpenId(p.id)} />
          ))}
        </CatalogGrid>
      )}

      <div className="mt-8 grid gap-4 xl:grid-cols-2">
        <CveFinder />
        <section className="rounded-lg border border-line bg-bg-1 p-4">
          <h2 className="mb-1 text-sm font-semibold">Downloads and mirror</h2>
          <p className="mb-3 text-xs text-ink-mute">Every download a pack makes is pinned by SHA-256. Keep the files on this machine so labs build the same way offline.</p>
          <Button asChild variant="secondary">
            <Link href="/settings/mirror">Open downloads and mirror</Link>
          </Button>
        </section>
      </div>

      <PackDrawer
        pack={open}
        usage={open ? usage.data?.usage[open.id] : undefined}
        onClose={() => setOpenId(null)}
        onSelfTest={() => open && setCheck({ open: true, packId: open.id })}
      />
      <VulhubImport open={importing} onClose={() => setImporting(false)} onRunChecks={() => setCheck({ open: true, packId: null })} />
      <CheckDialog open={check.open} packId={check.packId} onClose={() => setCheck((c) => ({ ...c, open: false }))} />
    </div>
  );
}
