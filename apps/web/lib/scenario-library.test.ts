import { describe, expect, it } from "vitest";

import type { ScenarioSummary } from "@/lib/api/client";
import { NO_SCENARIO_FILTERS, filterScenarios, groupBlocks, isFiltered, lengthBand, scenarioMeta } from "./scenario-library";

const s = (over: Partial<ScenarioSummary>): ScenarioSummary => ({
  id: "a", title: "Apache path traversal", description: "web", difficulty: "intro", tags: [], duration_seconds: 1500, slots: {}, steps: 6, questions: 5, points: 40,
  techniques: ["T1190"], tactics: ["initial", "exec"], cves: ["CVE-2021-41773"], needs: [], source: "bundled", needs_windows: false, ...over,
});

describe("scenario library", () => {
  const rows = [s({}), s({ id: "b", title: "Ransomware", difficulty: "advanced", duration_seconds: 4200, tactics: ["impact"], cves: [], questions: 0, needs_windows: true })];
  it("bands the length", () => {
    expect([1500, 1800, 3600, 3601].map(lengthBand)).toEqual(["short", "medium", "medium", "long"]);
  });
  it("filters by every control", () => {
    const run = (o: Partial<typeof NO_SCENARIO_FILTERS>) => filterScenarios(rows, { ...NO_SCENARIO_FILTERS, ...o }).map((x) => x.id);
    expect(run({})).toEqual(["a", "b"]);
    expect(run({ difficulty: "advanced" })).toEqual(["b"]);
    expect(run({ tactic: "impact" })).toEqual(["b"]);
    expect(run({ length: "long" })).toEqual(["b"]);
    expect(run({ windows: "yes" })).toEqual(["b"]);
    expect(run({ windows: "no" })).toEqual(["a"]);
    expect(run({ hasQuestions: true })).toEqual(["a"]);
    expect(run({ query: "cve-2021" })).toEqual(["a"]);
    expect(run({ query: "RANSOM" })).toEqual(["b"]);
    expect(isFiltered({ ...NO_SCENARIO_FILTERS, query: "x" })).toBe(true);
    expect(isFiltered(NO_SCENARIO_FILTERS)).toBe(false);
  });
  it("writes the meta line and groups blocks", () => {
    expect(scenarioMeta(s({}))).toBe("6 steps · 25 min · 5 questions · 40 points");
    expect(scenarioMeta(s({ steps: 1, questions: 1, points: 1 }))).toBe("1 step · 25 min · 1 question · 1 point");
    const g = groupBlocks([
      { id: "1", title: "a", group: "Execute", description: "", needs: [] },
      { id: "2", title: "b", group: "Seed", description: "", needs: [] },
      { id: "3", title: "c", group: "Execute", description: "", needs: [] },
    ]);
    expect(g.map((x) => [x.group, x.blocks.length])).toEqual([["Execute", 2], ["Seed", 1]]);
  });
});
