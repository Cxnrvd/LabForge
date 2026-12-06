import { describe, expect, it } from "vitest";

import {
  SCENARIOS,
  SCENARIO_GROUPS,
  SEGMENTS,
  segmentPhase,
} from "./wifi-run-sheet";

describe("wifi run sheet data", () => {
  it("has unique segment ids, so /webinar#segment-<id> links land on one card", () => {
    const ids = SEGMENTS.map((s) => s.id);
    expect(new Set(ids).size).toBe(ids.length);
  });

  it("only points segments at scenarios that exist", () => {
    const known = new Set(SCENARIOS.map((s) => s.id));
    for (const s of SEGMENTS)
      if (s.scenario) expect(known.has(s.scenario)).toBe(true);
  });

  it("lists every scenario once across the groups", () => {
    const all = SCENARIO_GROUPS.flatMap((g) => g.scenarios.map((s) => s.id));
    expect(new Set(all).size).toBe(all.length);
  });

  it("gives every segment a phase or none, never throws", () => {
    for (const s of SEGMENTS) expect(() => segmentPhase(s.id)).not.toThrow();
  });
});
