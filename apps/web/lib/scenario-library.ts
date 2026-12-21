import type { ScenarioBlock, ScenarioSummary } from "@/lib/api/client";

export type LengthBand = "any" | "short" | "medium" | "long";

export interface ScenarioFilters {
  query: string;
  difficulty: ScenarioSummary["difficulty"] | "any";
  tactic: string;
  length: LengthBand;
  windows: "any" | "yes" | "no";
  hasQuestions: boolean;
}

export const NO_SCENARIO_FILTERS: ScenarioFilters = { query: "", difficulty: "any", tactic: "any", length: "any", windows: "any", hasQuestions: false };

export const DIFFICULTY_LABEL: Record<ScenarioSummary["difficulty"], string> = { intro: "Beginner", intermediate: "Intermediate", advanced: "Advanced" };

/** Under 30 minutes, 30 to 60, over 60: by the scenario's own length. */
export function lengthBand(seconds: number): Exclude<LengthBand, "any"> {
  const min = seconds / 60;
  return min < 30 ? "short" : min <= 60 ? "medium" : "long";
}

export function isFiltered(f: ScenarioFilters): boolean {
  return JSON.stringify(f) !== JSON.stringify(NO_SCENARIO_FILTERS);
}

export function filterScenarios(rows: readonly ScenarioSummary[], f: ScenarioFilters): ScenarioSummary[] {
  const q = f.query.trim().toLowerCase();
  return rows.filter((s) => {
    if (f.difficulty !== "any" && s.difficulty !== f.difficulty) return false;
    if (f.tactic !== "any" && !s.tactics.includes(f.tactic)) return false;
    if (f.length !== "any" && lengthBand(s.duration_seconds) !== f.length) return false;
    if (f.windows === "yes" && !s.needs_windows) return false;
    if (f.windows === "no" && s.needs_windows) return false;
    if (f.hasQuestions && s.questions === 0) return false;
    if (!q) return true;
    return [s.id, s.title, s.description, ...s.cves, ...s.tags, ...s.techniques].some((t) => t.toLowerCase().includes(q));
  });
}

/** "6 steps · 25 min · 5 questions · 40 points" */
export function scenarioMeta(s: Pick<ScenarioSummary, "steps" | "duration_seconds" | "questions" | "points">): string {
  const plural = (n: number, w: string): string => `${n} ${w}${n === 1 ? "" : "s"}`;
  return [plural(s.steps, "step"), `${Math.max(1, Math.round(s.duration_seconds / 60))} min`, plural(s.questions, "question"), plural(s.points, "point")].join(" · ");
}

/** Group blocks for the catalog: Execute, Seed, Timing... in first-seen order. */
export function groupBlocks(blocks: readonly ScenarioBlock[]): { group: string; blocks: ScenarioBlock[] }[] {
  const out: { group: string; blocks: ScenarioBlock[] }[] = [];
  for (const b of blocks) {
    const hit = out.find((g) => g.group === b.group);
    if (hit) hit.blocks.push(b);
    else out.push({ group: b.group, blocks: [b] });
  }
  return out;
}
