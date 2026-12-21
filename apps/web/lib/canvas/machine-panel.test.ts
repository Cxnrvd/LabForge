import { describe, expect, it } from "vitest";

import type { TopologyNode } from "@labforge/schema";

import { addressOwner, freeFor, portClash } from "./machine-panel";

const node = (id: string, ip: string, host: string, extra: string[] = []) =>
  ({ id, config: { ip, hostname: host, interfaces: extra.map((e) => ({ zone_id: "z", ip: e })) } }) as unknown as TopologyNode;

describe("machine panel helpers", () => {
  it("reads a port clash out of a validator message", () => {
    expect(portClash("web01: packs apache-2.4.49 and nginx both use port 80")).toEqual({ port: "80", packs: ["apache-2.4.49", "nginx"] });
    expect(portClash("something else")).toBeNull();
  });
  it("finds who owns an address, interfaces included, never the machine itself", () => {
    const nodes = [node("a", "10.0.0.10", "web01"), node("b", "10.0.0.20", "db01", ["10.0.1.1"])];
    expect(addressOwner(nodes, "a", "10.0.0.20")).toBe("db01");
    expect(addressOwner(nodes, "a", "10.0.1.1")).toBe("db01");
    expect(addressOwner(nodes, "a", "10.0.0.10")).toBeNull();
  });
  it("picks the zone's free address when the machine is in a zone, else the lab's", () => {
    const plan = { zones: [], free: { z1: "10.1.0.5" }, zone_of: { a: "z1", b: null }, lab_free: "10.0.0.30" };
    expect(freeFor(plan, "a")).toBe("10.1.0.5");
    expect(freeFor(plan, "b")).toBe("10.0.0.30");
  });
});
