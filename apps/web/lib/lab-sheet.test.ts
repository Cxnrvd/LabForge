import { describe, expect, it } from "vitest";

import { connectionCaption, diagramChains } from "@/lib/lab-sheet";

const c = (from: string, to: string, port: number | null = null) => ({ from, to, port, protocol: "tcp" });

describe("diagramChains", () => {
  it("follows connections into chains and keeps lone machines", () => {
    const chains = diagramChains(
      ["kali", "web01", "db01", "ws01", "dc01", "siem01"],
      [c("kali", "web01", 80), c("web01", "db01", 3306), c("ws01", "dc01", 88)],
    );
    expect(chains).toEqual([["kali", "web01", "db01"], ["ws01", "dc01"], ["siem01"]]);
  });
  it("draws every connection even when a machine has two", () => {
    const chains = diagramChains(["a", "b", "c"], [c("a", "b"), c("a", "c")]);
    const edges = chains.flatMap((ch) => ch.slice(1).map((n, i) => `${ch[i]}>${n}`));
    expect(edges.sort()).toEqual(["a>b", "a>c"]);
  });
  it("survives a cycle", () => {
    const chains = diagramChains(["a", "b"], [c("a", "b"), c("b", "a")]);
    expect(chains.flat()).toContain("a");
    expect(chains.flat()).toContain("b");
  });
});

describe("connectionCaption", () => {
  it("names each connection and port", () => {
    expect(connectionCaption([c("kali", "web01", 80), c("a", "b")])).toBe(
      "Arrows show allowed connections: kali to web01 on 80, a to b.",
    );
  });
  it("is empty without connections", () => {
    expect(connectionCaption([])).toBe("");
  });
});
