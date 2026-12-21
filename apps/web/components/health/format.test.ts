import { describe, expect, it } from "vitest";

import { span, whenShort } from "./format";

describe("health check formats", () => {
  it("shows only the time for today and the date for earlier days", () => {
    const now = new Date(2026, 11, 21, 12, 0);
    expect(whenShort(new Date(2026, 11, 21, 2, 4).toISOString(), now)).toBe("02:04");
    expect(whenShort(new Date(2026, 11, 10, 2, 25).toISOString(), now)).toBe("10 Dec, 02:25");
    expect(whenShort(null, now)).toBe("");
  });
  it("writes durations in plain units", () => {
    expect(span(0.2)).toBe("1 s");
    expect(span(45)).toBe("45 s");
    expect(span(360)).toBe("6 min");
    expect(span(3900)).toBe("1 h 5 min");
  });
});
