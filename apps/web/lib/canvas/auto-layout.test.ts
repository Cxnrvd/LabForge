import { describe, expect, it } from "vitest";

import { fitZonesToNodes, layoutTopology } from "./auto-layout";

describe("layoutTopology", () => {
  it("keeps nodes a node width apart", () => {
    const out = layoutTopology([{ id: "a" }, { id: "b" }, { id: "c" }], [{ source: "a", target: "b" }, { source: "b", target: "c" }]);
    const xs = out.map((p) => p.position.x).sort((a, b) => a - b);
    expect(xs[1]! - xs[0]!).toBeGreaterThanOrEqual(104);
  });
});

describe("fitZonesToNodes", () => {
  it("wraps moved nodes and keeps a nested zone inside its parent", () => {
    const zones = [
      { id: "corp", box: { x: 0, y: 0, width: 600, height: 400 } },
      { id: "dmz", box: { x: 20, y: 20, width: 200, height: 160 } },
    ];
    const before = new Map([["a", { x: 60, y: 60 }], ["b", { x: 400, y: 300 }]]);
    const after = new Map([["a", { x: 500, y: 500 }], ["b", { x: 800, y: 500 }]]);
    const fitted = fitZonesToNodes(zones, before, after);
    const dmz = fitted.find((z) => z.id === "dmz")!.box;
    const corp = fitted.find((z) => z.id === "corp")!.box;
    expect(dmz.x).toBeLessThanOrEqual(500);
    expect(dmz.x + dmz.width).toBeGreaterThanOrEqual(604);
    expect(corp.x).toBeLessThanOrEqual(dmz.x);
    expect(corp.x + corp.width).toBeGreaterThanOrEqual(dmz.x + dmz.width);
    expect(corp.x + corp.width).toBeGreaterThanOrEqual(904);
  });

  it("leaves an empty zone alone", () => {
    const zones = [{ id: "z", box: { x: 5, y: 5, width: 100, height: 100 } }];
    expect(fitZonesToNodes(zones, new Map(), new Map())[0]!.box).toEqual(zones[0]!.box);
  });
});
