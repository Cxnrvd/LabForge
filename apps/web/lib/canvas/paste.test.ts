import { describe, expect, it } from "vitest";

import { clashTitle, nextName, planPaste, reviewProblems } from "@/lib/canvas/paste";

const free = (used: Set<string>): string => {
  for (let i = 10; i < 250; i++) if (!used.has(`10.10.0.${i}`)) return `10.10.0.${i}`;
  return "10.10.0.250";
};

describe("nextName", () => {
  it("counts up and keeps the width of the number", () => {
    expect(nextName("ws01", new Set(["ws01"]))).toBe("ws02");
    expect(nextName("ws09", new Set(["ws09"]))).toBe("ws10");
    expect(nextName("kali", new Set(["kali"]))).toBe("kali2");
  });
  it("skips names that are taken", () => {
    expect(nextName("ws01", new Set(["ws01", "ws02"]))).toBe("ws03");
  });
});

describe("planPaste", () => {
  const existing = [
    { hostname: "ws01", ip: "10.10.0.30" },
    { hostname: "dc01", ip: "10.10.0.10" },
  ];
  it("keeps names and addresses that are free", () => {
    const plan = planPaste([{ id: "a", hostname: "web01", ip: "10.10.0.40" }], existing, free);
    expect(plan.clashes).toEqual([]);
    expect(plan.items[0]).toMatchObject({ hostname: "web01", ip: "10.10.0.40" });
  });
  it("re-numbers clashes, including clashes between pasted machines", () => {
    const plan = planPaste(
      [
        { id: "a", hostname: "ws01", ip: "10.10.0.30" },
        { id: "b", hostname: "ws01", ip: "10.10.0.31" },
      ],
      existing,
      free,
    );
    expect(plan.items.map((i) => i.hostname)).toEqual(["ws02", "ws03"]);
    expect(plan.items[0]!.ip).not.toBe("10.10.0.30");
    expect(new Set(plan.items.map((i) => i.ip)).size).toBe(2);
    expect(clashTitle(plan.clashes)).toBe("1 IP and 2 hostnames clash");
  });
  it("has no title when nothing clashes", () => {
    expect(clashTitle([])).toBeNull();
  });
});

describe("reviewProblems", () => {
  it("flags bad and taken values", () => {
    const existing = [{ hostname: "ws01", ip: "10.10.0.30" }];
    const problems = reviewProblems(
      [
        { sourceId: "a", hostname: "ws01", ip: "10.10.0.31" },
        { sourceId: "b", hostname: "ok", ip: "10.10.0.30" },
        { sourceId: "c", hostname: "bad name", ip: "10.10.0.32" },
        { sourceId: "d", hostname: "fine", ip: "10.10.0.300" },
        { sourceId: "e", hostname: "good", ip: "10.10.0.33" },
      ],
      existing,
    );
    expect(Object.keys(problems)).toEqual(["0", "1", "2", "3"]);
  });
});
