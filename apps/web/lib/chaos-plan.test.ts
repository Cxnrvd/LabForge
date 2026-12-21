import { describe, expect, it } from "vitest";

import { axis, bar, clock, lanes, parseOffset } from "@/lib/chaos-plan";

describe("clock", () => {
  it("writes minutes and seconds, and hours when needed", () => {
    expect(clock(0)).toBe("T+00:00");
    expect(clock(300)).toBe("T+05:00");
    expect(clock(3725)).toBe("T+1:02:05");
  });
});

describe("parseOffset", () => {
  it("reads a plain number as minutes", () => {
    expect(parseOffset("5")).toBe(300);
    expect(parseOffset("0")).toBe(0);
  });
  it("reads mm:ss and h:mm:ss", () => {
    expect(parseOffset("5:30")).toBe(330);
    expect(parseOffset("1:05:00")).toBe(3900);
  });
  it("refuses anything else", () => {
    for (const bad of ["", "abc", "-1", "1:2:3:4", "5 min"]) expect(parseOffset(bad)).toBeNull();
  });
});

describe("axis and bars", () => {
  it("covers at least five minutes and rounds up to a tick", () => {
    expect(axis([]).length).toBe(300);
    const a = axis([{ id: "a", at: 600, seconds: 400, host: "web" }]);
    expect(a.length).toBe(1200);
    expect(a.ticks).toEqual([0, 300, 600, 900, 1200]);
  });
  it("places a bar as a share of the axis", () => {
    expect(bar({ id: "a", at: 300, seconds: 300, host: "web" }, 1200)).toEqual({ left: 25, width: 25 });
    expect(bar({ id: "a", at: 0, seconds: 1, host: "web" }, 3600).width).toBe(8);
  });
  it("lists each machine once", () => {
    expect(lanes([{ id: "1", at: 0, seconds: 5, host: "b" }, { id: "2", at: 1, seconds: 5, host: "a" }, { id: "3", at: 2, seconds: 5, host: "b" }])).toEqual(["b", "a"]);
  });
});
