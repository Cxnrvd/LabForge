import { describe, expect, it } from "vitest";
import { defaultPattern, stampName, stampNames, stampPosition } from "./stamp";

describe("stamp copies", () => {
  it("names from a pattern", () => {
    expect(stampName("ws{nn}", 3)).toBe("ws03");
    expect(stampName("ws{n}", 12)).toBe("ws12");
    expect(stampName("desk", 2)).toBe("desk02");
    expect(defaultPattern("ws01")).toBe("ws{nn}");
  });
  it("skips taken names, ignoring case", () => {
    expect(stampNames("ws{nn}", 3, ["WS01", "ws03"]).names).toEqual(["ws02", "ws04", "ws05"]);
  });
  it("refuses a bad count or pattern", () => {
    expect(stampNames("ws{nn}", 0, []).error).toBeTruthy();
    expect(stampNames("ws{nn}", 51, []).error).toBeTruthy();
    expect(stampNames("ws {nn}", 2, []).error).toMatch(/valid/);
  });
  it("lays copies out without stacking them", () => {
    for (const layout of ["row", "grid", "around"] as const) {
      const pts = Array.from({ length: 10 }, (_, i) => stampPosition(layout, i, 10, 0, 0));
      pts.push({ x: 0, y: 0 });
      expect(new Set(pts.map((p) => `${p.x},${p.y}`)).size).toBe(11);
    }
  });
});

describe("stamp into a zone", () => {
  it("starts the layout inside the zone", async () => {
    const { stampOrigin, stampPosition } = await import("./stamp");
    const zone = { x: 1000, y: 500, width: 600, height: 400 };
    const o = stampOrigin("row", zone);
    const first = stampPosition("row", 0, 3, o.x, o.y);
    expect(first.x).toBeGreaterThan(zone.x);
    expect(first.y).toBeGreaterThan(zone.y);
    const c = stampOrigin("around", zone);
    expect(c.x).toBeGreaterThan(zone.x);
    expect(c.x).toBeLessThan(zone.x + zone.width);
  });
});
