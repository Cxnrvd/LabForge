import { describe, expect, it } from "vitest";

import { profileInitials, relativeTime } from "./profile";

describe("profileInitials", () => {
  it("takes letters from the name and honours an override", () => {
    expect(profileInitials("Conrad Mills")).toBe("CM");
    expect(profileInitials("conrad")).toBe("CO");
    expect(profileInitials("Conrad Mills", "xy")).toBe("XY");
    expect(profileInitials("")).toBe("?");
  });
});

describe("relativeTime", () => {
  it("rounds to a short label", () => {
    const now = 1_000_000_000;
    expect(relativeTime(now - 10_000, now)).toBe("just now");
    expect(relativeTime(now - 4 * 60_000, now)).toBe("4m ago");
    expect(relativeTime(now - 3 * 3_600_000, now)).toBe("3h ago");
  });
});
