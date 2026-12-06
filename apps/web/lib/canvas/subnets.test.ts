import { describe, expect, it } from "vitest";

import { allocateSubnet, cidrsOverlap, nextHostIn, parseCidr, smallestContaining } from "./subnets";

describe("subnets", () => {
  it("allocates the next free block", () => {
    expect(allocateSubnet("10.0.0.0/16", 24, [])).toBe("10.0.0.0/24");
    expect(allocateSubnet("10.0.0.0/16", 24, ["10.0.0.0/24", "10.0.1.0/24"])).toBe("10.0.2.0/24");
    expect(allocateSubnet("10.0.0.0/24", 24, ["10.0.0.0/24"])).toBeNull();
    expect(allocateSubnet("10.0.0.0/24", 16, [])).toBeNull();
  });

  it("detects overlap", () => {
    expect(cidrsOverlap("10.0.0.0/16", "10.0.5.0/24")).toBe(true);
    expect(cidrsOverlap("10.0.1.0/24", "10.0.2.0/24")).toBe(false);
  });

  it("starts at the first host and skips used addresses", () => {
    expect(nextHostIn("192.168.56.0/24", new Set(), 10)).toBe("192.168.56.10");
    expect(nextHostIn("192.168.56.0/24", new Set(["192.168.56.10"]), 10)).toBe("192.168.56.11");
    expect(nextHostIn("10.0.0.0/30", new Set(), 10)).toBe("10.0.0.1");
  });

  it("normalises a host address to its network", () => {
    expect(parseCidr("192.168.57.10/24")?.base).toBe(parseCidr("192.168.57.0/24")?.base);
  });

  it("picks the smallest containing zone", () => {
    const zones = [
      { id: "corp", box: { x: 0, y: 0, width: 500, height: 500 } },
      { id: "dmz", box: { x: 50, y: 50, width: 100, height: 100 } },
    ];
    expect(smallestContaining(zones, 80, 80)?.id).toBe("dmz");
    expect(smallestContaining(zones, 300, 300)?.id).toBe("corp");
    expect(smallestContaining(zones, 900, 900)).toBeNull();
  });
});
