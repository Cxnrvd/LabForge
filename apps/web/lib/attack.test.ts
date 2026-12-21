import { describe, expect, it } from "vitest";

import { TACTICS } from "@/lib/attack";

describe("ATT&CK tactics", () => {
  it("has the fourteen tactics in kill-chain order", () => {
    expect(TACTICS).toHaveLength(14);
    expect(TACTICS[0]?.label).toBe("Reconnaissance");
    expect(TACTICS[13]?.label).toBe("Impact");
  });

  it("gives every tactic its own id, technique and colour token", () => {
    for (const key of ["id", "technique", "color"] as const) {
      expect(new Set(TACTICS.map((t) => t[key])).size).toBe(TACTICS.length);
    }
    for (const t of TACTICS) expect(t.color).toMatch(/^--t-/);
  });
});
