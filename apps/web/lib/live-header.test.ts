import { describe, expect, it } from "vitest";

import { builtAgo } from "@/lib/live";

describe("builtAgo", () => {
  const now = Date.parse("2026-12-11T15:00:00Z");
  it("reads like the design", () => {
    expect(builtAgo("2026-12-11T14:59:40Z", now)).toBe("Built just now");
    expect(builtAgo("2026-12-11T14:40:00Z", now)).toBe("Built 20 min ago");
    expect(builtAgo("2026-12-11T12:46:00Z", now)).toBe("Built 2 h 14 min ago");
    expect(builtAgo("2026-12-05T15:00:00Z", now)).toBe("Built 6 days ago");
    expect(builtAgo(undefined, now)).toBe("");
  });
});
