import { describe, expect, it } from "vitest";

import { breadcrumbFor } from "@/components/shell/breadcrumbs";
import { isActive, NAV } from "@/components/shell/nav";

const items = NAV.flatMap((g) => g.items);
const find = (label: string) => {
  const item = items.find((i) => i.label === label);
  if (!item) throw new Error(`no nav item ${label}`);
  return item;
};

describe("sidebar navigation", () => {
  it("lists the five groups from the design in order", () => {
    expect(NAV.map((g) => g.label)).toEqual(["Workspace", "Catalog", "Build", "Operate", "System"]);
  });

  it("has one entry per address", () => {
    const hrefs = items.map((i) => i.href);
    expect(new Set(hrefs).size).toBe(hrefs.length);
  });

  it("marks Canvas active only on /build, not on its sub pages", () => {
    expect(isActive("/build", find("Canvas"))).toBe(true);
    expect(isActive("/build/validate", find("Canvas"))).toBe(false);
    expect(isActive("/build/validate", find("Validation"))).toBe(true);
    expect(isActive("/build/generate", find("Launch"))).toBe(true);
  });

  it("marks Home active only on /", () => {
    expect(isActive("/", find("Home"))).toBe(true);
    expect(isActive("/labs", find("Home"))).toBe(false);
  });

  it("marks a section active on its detail pages", () => {
    expect(isActive("/labs/12", find("Labs"))).toBe(true);
    expect(isActive("/monitor/3", find("Monitor"))).toBe(true);
    expect(isActive("/labsx", find("Labs"))).toBe(false);
  });

  it("never says node in a label", () => {
    for (const i of items) expect(i.label).not.toMatch(/node/i);
  });
});

describe("breadcrumbs", () => {
  it("names pages as the sidebar does", () => {
    expect(breadcrumbFor("/")).toEqual(["Workspace", "Home"]);
    expect(breadcrumbFor("/build/validate")).toEqual(["Build", "Validation"]);
    expect(breadcrumbFor("/labs/4")).toEqual(["Workspace", "Labs", "4"]);
    expect(breadcrumbFor("/design-system")).toEqual(["System", "Design system"]);
  });
});
