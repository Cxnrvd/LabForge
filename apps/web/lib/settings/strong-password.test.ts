import { describe, expect, it } from "vitest";

import { generateStrongPassword } from "./strong-password";

describe("generateStrongPassword", () => {
  it("is long, mixed and never contains a character the schema refuses", () => {
    for (let i = 0; i < 200; i += 1) {
      const p = generateStrongPassword();
      expect(p).toHaveLength(16);
      expect(p).toMatch(/[A-Za-z]/);
      expect(p).toMatch(/[0-9]/);
      expect(p).toMatch(/[-_.!@#%^*+=]/);
      expect(p).toMatch(/^[^"'`$;\\\r\n]+$/);
    }
  });

  it("does not repeat", () => {
    const seen = new Set(Array.from({ length: 100 }, () => generateStrongPassword()));
    expect(seen.size).toBe(100);
  });
});
