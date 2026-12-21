import { describe, expect, it } from "vitest";
import type { LabConfig } from "@labforge/schema";
import { reachability } from "./reachability";

const node = (id: string, hostname: string) => ({ id, config: { hostname } }) as unknown as LabConfig["nodes"][number];
const lab = (enforce: boolean, edges: Partial<LabConfig["edges"][number]>[]) =>
  ({ nodes: [node("a", "kali"), node("b", "web"), node("c", "db")], edges, enforce_edges: enforce }) as unknown as LabConfig;

describe("reachability", () => {
  it("shows allowed edges and blocks the rest when enforced", () => {
    const { cell } = reachability(lab(true, [{ source: "a", target: "b", protocol: "tcp", port: 80 }]));
    expect(cell("a", "b")).toMatchObject({ kind: "allowed", text: "tcp/80 allowed" });
    expect(cell("b", "a").kind).toBe("blocked");
    expect(cell("a", "a").kind).toBe("self");
  });
  it("treats two-way edges as both directions and deny wins", () => {
    const { cell } = reachability(lab(true, [{ source: "a", target: "b", protocol: "tcp", port: 22, bidirectional: true }, { source: "a", target: "b", protocol: "tcp", port: 22, rule: "deny" }]));
    expect(cell("a", "b").kind).toBe("denied");
    expect(cell("b", "a").kind).toBe("allowed");
  });
  it("says open when rules are not enforced", () => {
    expect(reachability(lab(false, [])).cell("a", "c").kind).toBe("open");
  });
});
