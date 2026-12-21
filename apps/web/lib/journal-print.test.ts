import { describe, expect, it } from "vitest";

import { journalStamp } from "@/lib/journal-print";

describe("journalStamp", () => {
  it("writes UTC date and time with zero padding", () => {
    expect(journalStamp(Date.UTC(2026, 0, 5, 3, 7) / 1000)).toBe("2026-01-05 03:07 UTC");
  });
});
