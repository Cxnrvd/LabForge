import { describe, expect, it } from "vitest";

import { SPEEDS, clockT, countdown, currentStep, durationAt, elapsed, span, stepsDone } from "./scenario";

describe("scenario helpers", () => {
  it("writes times", () => {
    expect(clockT(462)).toBe("T+00:07:42");
    expect(clockT(3725)).toBe("T+01:02:05");
    expect(span(750)).toBe("12 min 30 s");
    expect(span(45)).toBe("45 s");
    expect(span(3900)).toBe("1 h 05 min");
    expect(countdown(71.2)).toBe("in 1:12");
  });
  it("gives the length at a speed", () => {
    expect(durationAt(1500, SPEEDS[1])).toBe("12 min 30 s at 2×");
    expect(durationAt(1500, SPEEDS[0])).toBe("25 min at real time");
    expect(durationAt(1500, SPEEDS[4])).toBe("no waits");
  });
  it("counts scenario time through a speed-up and stops at the end", () => {
    const start = "2026-12-11T10:00:00Z";
    const now = Date.parse("2026-12-11T10:01:00Z");
    expect(elapsed({ started_at: start, finished_at: null, time_scale: 1, status: "running" }, now)).toBe(60);
    expect(elapsed({ started_at: start, finished_at: null, time_scale: 0.5, status: "running" }, now)).toBe(120);
    expect(elapsed({ started_at: start, finished_at: "2026-12-11T10:00:30Z", time_scale: 1, status: "done" }, now)).toBe(30);
  });
  it("finds the current step", () => {
    expect(currentStep([{ status: "ok" }, { status: "running" }, { status: "pending" }])).toBe(1);
    expect(currentStep([{ status: "ok" }, { status: "pending" }])).toBe(1);
    expect(currentStep([{ status: "ok" }])).toBe(-1);
    expect(stepsDone([{ status: "ok" }, { status: "failed" }, { status: "ok" }])).toBe(2);
  });
});
