import { describe, expect, it } from "vitest";

import { expiryChip, expiryMachines, idleChip } from "@/lib/lab-insights";

const eval_ = (days: number, expired = false, show = true) => ({
  expires_at: "2027-01-01T00:00:00Z",
  days_left: days,
  expired,
  show,
  machines: [
    { hostname: "ws01", os: "windows_11" },
    { hostname: "dc01", os: "windows_server_2022" },
    { hostname: "ws02", os: "windows_11" },
  ],
});

describe("expiryChip", () => {
  it("warns with the days left", () => {
    expect(expiryChip(eval_(9))).toEqual({ tone: "warn", text: "Windows eval expires in 9 days" });
    expect(expiryChip(eval_(1))?.text).toBe("Windows eval expires in 1 day");
  });
  it("says Expired in the error tone", () => {
    expect(expiryChip(eval_(0, true))).toEqual({ tone: "err", text: "Expired" });
  });
  it("stays quiet until it is close", () => {
    expect(expiryChip(eval_(60, false, false))).toBeNull();
    expect(expiryChip(null)).toBeNull();
  });
});

describe("idleChip", () => {
  it("counts minutes", () => {
    expect(idleChip(12)).toBe("Pauses in 12 min");
    expect(idleChip(0)).toBe("Pauses soon");
    expect(idleChip(null)).toBeNull();
  });
});

describe("expiryMachines", () => {
  it("joins names", () => {
    expect(expiryMachines(eval_(9))).toBe("ws01, dc01 and ws02");
  });
});
