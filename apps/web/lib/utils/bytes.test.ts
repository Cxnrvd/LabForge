import { describe, expect, it } from "vitest";

import { formatBytes } from "@/lib/utils/bytes";

describe("formatBytes", () => {
  it("scales units", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(12_000)).toBe("12 KB");
    expect(formatBytes(4_400_000_000)).toBe("4.4 GB");
    expect(formatBytes(310_000_000)).toBe("310 MB");
  });
  it("handles junk", () => {
    expect(formatBytes(Number.NaN)).toBe("0 B");
  });
});
