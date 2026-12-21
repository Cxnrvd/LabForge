import { describe, expect, it } from "vitest";

import { ago, daysAgo, fmtSize, parseQuota, quotaText, shortWhen, unusedFor } from "./hub-format";

const now = new Date("2026-12-21T12:00:00");

describe("hub format", () => {
  it("formats sizes", () => {
    expect(fmtSize(6.1 * 1024 ** 3)).toBe("6.1 GB");
    expect(fmtSize(76 * 1024 ** 3)).toBe("76 GB");
    expect(fmtSize(0)).toBe("0 GB");
    expect(fmtSize(5 * 1024 ** 2)).toBe("5.0 MB");
  });
  it("says how long ago", () => {
    expect(daysAgo(null, now)).toBe("Not recorded");
    expect(daysAgo("2026-12-21T01:00:00", now)).toBe("Today");
    expect(daysAgo("2026-12-20T01:00:00", now)).toBe("Yesterday");
    expect(daysAgo("2026-11-10T12:00:00", now)).toBe("41 days ago");
    expect(ago("2026-12-21T11:58:00", now)).toBe("2 min ago");
    expect(ago("2026-12-21T10:00:00", now)).toBe("2 h ago");
  });
  it("finds unused items", () => {
    expect(unusedFor("2026-11-10T12:00:00", [], 30, now)).toBe(true);
    expect(unusedFor("2026-11-10T12:00:00", ["Acme"], 30, now)).toBe(false);
    expect(unusedFor("2026-12-20T12:00:00", [], 30, now)).toBe(false);
    expect(unusedFor(null, [], 30, now)).toBe(true);
  });
  it("parses quota cells", () => {
    expect(parseQuota("64 GB")).toBe(64);
    expect(parseQuota("0")).toBe(0);
    expect(parseQuota(" ")).toBeNull();
    expect(parseQuota("lots")).toBeUndefined();
    expect(parseQuota("-1")).toBeUndefined();
    expect(quotaText(64, "GB")).toBe("64 GB");
    expect(quotaText(null)).toBe("");
  });
  it("shortens dates", () => {
    expect(shortWhen(null, now)).toBe("Never");
    expect(shortWhen("2026-12-21T02:00:00", now)).toBe("Today 02:00");
    expect(shortWhen("2026-12-20T09:05:00", now)).toBe("Yesterday 09:05");
  });
});
