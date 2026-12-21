"use client";

/**
 * /scenarios: the scenario library (cards, a detail drawer, a lab picker) and the building blocks
 * a scenario is made of. Scenarios are YAML files; imported ones are kept in the config folder.
 */

import * as React from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Flag, RefreshCw, Search, ShieldAlert, Upload, Wrench } from "lucide-react";

import { FilterMenu } from "@/components/packs/filter-menu";
import { CatalogCard, CatalogGrid, CatalogLoading, FilterBar, PageHead } from "@/components/patterns/catalog";
import { ImportDialog } from "@/components/scenarios/import-dialog";
import { LabPicker } from "@/components/scenarios/lab-picker";
import { ScenarioDrawer } from "@/components/scenarios/scenario-drawer";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { InputWithIcon } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { TacticChip } from "@/components/ui/tactic-chip";
import { notify } from "@/components/ui/toaster";
import { api, type ScenarioSummary } from "@/lib/api/client";
import { TACTICS } from "@/lib/attack";
import { DIFFICULTY_LABEL, NO_SCENARIO_FILTERS, filterScenarios, groupBlocks, isFiltered, scenarioMeta, type ScenarioFilters } from "@/lib/scenario-library";

type View = "scenarios" | "blocks";

export default function ScenariosPage(): React.ReactElement {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["scenarios"], queryFn: () => api.listScenarios(), staleTime: 60_000 });
  const blocks = useQuery({ queryKey: ["scenario-blocks"], queryFn: () => api.scenarioBlocks(), staleTime: Infinity });
  const [view, setView] = React.useState<View>("scenarios");
  const [filters, setFilters] = React.useState<ScenarioFilters>(NO_SCENARIO_FILTERS);
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [picking, setPicking] = React.useState<ScenarioSummary | null>(null);
  const [importing, setImporting] = React.useState(false);

  const all = React.useMemo(() => list.data?.scenarios ?? [], [list.data]);
  const invalid = Object.entries(list.data?.invalid ?? {});
  const shown = React.useMemo(() => filterScenarios(all, filters), [all, filters]);
  const open = all.find((s) => s.id === openId) ?? null;
  const set = <K extends keyof ScenarioFilters>(k: K, v: ScenarioFilters[K]): void => setFilters((f) => ({ ...f, [k]: v }));
  const blockCount = blocks.data?.blocks.length ?? 0;
  const tacticsInUse = TACTICS.filter((t) => all.some((s) => s.tactics.includes(t.id)));
  const difficulties = (["intro", "intermediate", "advanced"] as const).filter((d) => all.some((s) => s.difficulty === d));

  const reload = async (): Promise<void> => {
    try {
      await api.reloadScenarios();
      await qc.invalidateQueries({ queryKey: ["scenarios"] });
      notify.success("Scenario library reloaded");
    } catch {
      notify.error("Could not reload the library");
    }
  };

  return (
    <div className="px-6 pb-6 pt-4">
      <PageHead
        title="Scenarios"
        description={`Timed attack scripts with questions and a debrief.${list.isSuccess ? ` ${all.length} scenario${all.length === 1 ? "" : "s"}` : ""}${blocks.isSuccess ? ` · ${blockCount} building blocks` : ""}.`}
        actions={
          <>
            <Button variant="secondary" onClick={() => void reload()}>
              <RefreshCw aria-hidden="true" /> Reload
            </Button>
            <Button asChild><Link href="/scenarios/editor">New scenario</Link></Button>
            <Button asChild variant="secondary"><Link href="/tabletop">Tabletop (no lab)</Link></Button>
            <Button variant="secondary" onClick={() => setImporting(true)}>
              <Upload aria-hidden="true" /> Import YAML…
            </Button>
          </>
        }
      />

      <div className="mb-4">
        <Segmented
          aria-label="Library"
          value={view}
          onChange={setView}
          options={[
            { value: "scenarios", label: "Scenarios" },
            { value: "blocks", label: "Building blocks" },
          ]}
        />
      </div>

      {view === "scenarios" ? (
        <>
          <FilterBar>
            <div className="flex flex-wrap items-center gap-2">
              <InputWithIcon
                icon={<Search aria-hidden="true" />}
                className="w-[260px]"
                aria-label="Search scenarios"
                placeholder="Search scenarios, CVEs, techniques"
                value={filters.query}
                onChange={(e) => set("query", e.target.value)}
              />
              <div role="group" aria-label="Difficulty" className="flex flex-wrap items-center gap-1.5">
                <Chip active={filters.difficulty === "any"} aria-pressed={filters.difficulty === "any"} onClick={() => set("difficulty", "any")} className="h-[30px] rounded-full px-3 text-xs">
                  All <span className="font-mono">{all.length}</span>
                </Chip>
                {difficulties.map((d) => (
                  <Chip key={d} active={filters.difficulty === d} aria-pressed={filters.difficulty === d} onClick={() => set("difficulty", d)} className="h-[30px] rounded-full px-3 text-xs">
                    {DIFFICULTY_LABEL[d]} <span className="font-mono">{all.filter((s) => s.difficulty === d).length}</span>
                  </Chip>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <FilterMenu name="Tactic" value={filters.tactic} onChange={(v) => set("tactic", v)} options={[{ value: "any", label: "Any" }, ...tacticsInUse.map((t) => ({ value: t.id, label: t.label }))]} />
              <FilterMenu
                name="Length"
                value={filters.length}
                onChange={(v) => set("length", v as ScenarioFilters["length"])}
                options={[
                  { value: "any", label: "Any" },
                  { value: "short", label: "Under 30 min" },
                  { value: "medium", label: "30 to 60 min" },
                  { value: "long", label: "Over 60 min" },
                ]}
              />
              <FilterMenu
                name="Needs"
                value={filters.windows}
                onChange={(v) => set("windows", v as ScenarioFilters["windows"])}
                options={[
                  { value: "any", label: "Anything" },
                  { value: "yes", label: "Windows" },
                  { value: "no", label: "No Windows" },
                ]}
              />
              <FilterMenu name="Questions" value={filters.hasQuestions ? "yes" : "any"} onChange={(v) => set("hasQuestions", v === "yes")} options={[{ value: "any", label: "Any" }, { value: "yes", label: "Has questions" }]} />
              {isFiltered(filters) && (
                <Button variant="ghost" size="sm" onClick={() => setFilters(NO_SCENARIO_FILTERS)}>
                  Clear all
                </Button>
              )}
            </div>
          </FilterBar>

          {invalid.length > 0 && (
            <p role="status" className="mb-3 text-xs text-warn">
              {invalid.length} scenario file{invalid.length === 1 ? "" : "s"} could not be loaded: {invalid.map(([id, why]) => `${id} (${why})`).join("; ")}
            </p>
          )}

          {list.isPending ? (
            <CatalogLoading />
          ) : list.isError ? (
            <EmptyState Icon={ShieldAlert} title="Couldn't load the scenarios" description="LabForge can't read the scenario library. Check that the API is running, then try again." action={{ label: "Retry", onClick: () => void list.refetch() }} />
          ) : shown.length === 0 ? (
            <EmptyState Icon={Flag} title="No scenarios match these filters" description="Try removing a filter, or search for a CVE or technique." action={{ label: "Clear filters", onClick: () => setFilters(NO_SCENARIO_FILTERS) }} />
          ) : (
            <CatalogGrid>
              {shown.map((s) => (
                <CatalogCard
                  key={s.id}
                  title={s.title}
                  id={s.cves[0] ?? "No CVE"}
                  icon={<Flag aria-hidden="true" />}
                  description={s.description}
                  meta={<span className="text-xs text-ink-mute">{scenarioMeta(s)}</span>}
                  chips={
                    <>
                      {s.tags.includes("emulation-plan") && <span className="inline-flex h-5 items-center rounded border border-info/40 bg-info-t px-1.5 text-[11px] text-info-fg">Emulation plan</span>}
                      {s.tactics.slice(0, 3).map((id) => {
                        const t = TACTICS.find((x) => x.id === id);
                        return t ? <TacticChip key={id} tactic={t} showTechnique={false} /> : null;
                      })}
                      {s.tactics.length > 3 && <span className="text-[11px] text-ink-mute">+{s.tactics.length - 3}</span>}
                    </>
                  }
                  footer={
                    <>
                      <Button variant="ghost" size="sm" onClick={() => setOpenId(s.id)}>
                        Details
                      </Button>
                      <Button variant="secondary" size="sm" onClick={() => setPicking(s)}>
                        Use in a lab
                      </Button>
                    </>
                  }
                />
              ))}
            </CatalogGrid>
          )}
        </>
      ) : blocks.isPending ? (
        <CatalogLoading />
      ) : blocks.isError ? (
        <EmptyState Icon={ShieldAlert} title="Couldn't load the building blocks" action={{ label: "Retry", onClick: () => void blocks.refetch() }} />
      ) : (
        <div className="space-y-6">
          <p className="max-w-[70ch] text-[13px] text-ink-mute">The kinds of step a scenario file is made of. Write them in YAML and import the file; a visual editor is not built yet.</p>
          {groupBlocks(blocks.data.blocks).map((g) => (
            <section key={g.group} aria-label={g.group}>
              <h2 className="mb-2 text-xs font-semibold text-ink-mute">{g.group}</h2>
              <CatalogGrid>
                {g.blocks.map((b) => (
                  <CatalogCard
                    key={b.id}
                    title={b.title}
                    id={b.id}
                    icon={<Wrench aria-hidden="true" />}
                    description={b.description}
                    meta={<span className="text-xs text-ink-mute">{b.needs.length ? `Needs ${b.needs.join(", ")}` : "No settings"}</span>}
                  />
                ))}
              </CatalogGrid>
            </section>
          ))}
        </div>
      )}

      <ScenarioDrawer scenario={open} onClose={() => setOpenId(null)} onUse={(s) => setPicking(s)} />
      <LabPicker scenario={picking} onClose={() => setPicking(null)} />
      <ImportDialog open={importing} onClose={() => setImporting(false)} />
    </div>
  );
}
