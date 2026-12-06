import { describe, expect, it } from "vitest";

import { activeNavHref } from "./nav";

const HREFS = [
  "/",
  "/build",
  "/build/validate",
  "/build/generate",
  "/labs",
  "/wifi-lab",
];

describe("activeNavHref", () => {
  it("matches the home page only exactly", () => {
    expect(activeNavHref("/", HREFS)).toBe("/");
    expect(activeNavHref("/unknown", HREFS)).toBeUndefined();
  });
  it("prefers the most specific entry", () => {
    expect(activeNavHref("/build/generate", HREFS)).toBe("/build/generate");
    expect(activeNavHref("/build", HREFS)).toBe("/build");
  });
  it("matches nested routes", () => {
    expect(activeNavHref("/labs/7", HREFS)).toBe("/labs");
  });
  it("does not match on a shared prefix", () => {
    expect(activeNavHref("/labsx", HREFS)).toBeUndefined();
  });
});
