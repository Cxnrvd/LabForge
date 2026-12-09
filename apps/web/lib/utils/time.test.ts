import { describe, expect, it } from "vitest";

import { parseServerTime } from "./time";

describe("parseServerTime", () => {
  it("reads a time with no zone as UTC", () => {
    expect(parseServerTime("2026-12-09T20:50:26.114249")).toBe(Date.parse("2026-12-09T20:50:26.114249Z"));
  });
  it("leaves times that already have a zone alone", () => {
    expect(parseServerTime("2026-12-09T20:50:26Z")).toBe(Date.parse("2026-12-09T20:50:26Z"));
    expect(parseServerTime("2026-12-09T23:50:26+03:00")).toBe(Date.parse("2026-12-09T20:50:26Z"));
  });
  it("gives NaN for nothing", () => {
    expect(Number.isNaN(parseServerTime(""))).toBe(true);
  });
});
