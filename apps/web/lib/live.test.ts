import { describe, expect, it } from "vitest";

import type { LabEvent, PackVerifyResults } from "@/lib/api/client";
import { buildSteps, checkTally, eventClock, eventSpark, machinesUp } from "./live";

describe("live tab helpers", () => {
  it("sets the current build step from the slowest machine", () => {
    const s = (per: Parameters<typeof buildSteps>[0], failed = false) => buildSteps(per, "virtualbox", failed).map((x) => x.state);
    expect(s({ a: "booting", b: "provisioning" })).toEqual(["done", "done", "current", "todo", "todo"]);
    expect(s({ a: "provisioning" })).toEqual(["done", "done", "done", "current", "todo"]);
    expect(s({ a: "ready", b: "ready" })).toEqual(["done", "done", "done", "done", "done"]);
    expect(s({ a: "booting" }, true)[2]).toBe("failed");
    expect(buildSteps({}, "docker", false)[1]!.title).toBe("Pull images");
  });
  it("counts machines and checks", () => {
    expect(machinesUp(["running", "exited", "running"])).toEqual({ up: 2, total: 3 });
    const v = { ran_at: "x", hosts: { a: { status: "failed", error: null, checks: [{ pack: "p", check: "c", status: "ok", detail: "" }, { pack: "p", check: "d", status: "fail", detail: "" }] } } } as PackVerifyResults;
    expect(checkTally(v)).toEqual({ passing: 1, total: 2 });
    expect(checkTally(null)).toBeNull();
    expect(checkTally({ ran_at: "x", hosts: {} })).toBeNull();
  });
  it("buckets events over the last hour", () => {
    const now = Date.parse("2026-12-11T15:00:00Z");
    const ev = (iso: string): LabEvent => ({ at: iso, kind: "up", machine: null, title: "", detail: "" });
    const spark = eventSpark([ev("2026-12-11T14:59:00Z"), ev("2026-12-11T14:58:00Z"), ev("2026-12-11T14:00:30Z"), ev("2026-12-11T13:00:00Z")], now);
    expect(spark).toHaveLength(12);
    expect(spark[11]).toBe(2);
    expect(spark[0]).toBe(1);
    expect(spark.reduce((a, b) => a + b, 0)).toBe(3);
    expect(eventClock("nope")).toBe("n/a");
  });
});

describe("parseTime", () => {
  it("reads a time with no zone as UTC", async () => {
    const { parseTime } = await import("./live");
    expect(parseTime("2026-12-11T12:00:00")).toBe(Date.parse("2026-12-11T12:00:00Z"));
    expect(parseTime("2026-12-11T12:00:00+03:00")).toBe(Date.parse("2026-12-11T09:00:00Z"));
    expect(parseTime("2026-12-11T12:00:00Z")).toBe(Date.parse("2026-12-11T12:00:00Z"));
    expect(Number.isNaN(parseTime(undefined))).toBe(true);
  });
});

describe("failed build step", () => {
  it("puts the failure at provisioning once any machine got that far", async () => {
    const { buildSteps } = await import("./live");
    const s = (per: Parameters<typeof buildSteps>[0]) => buildSteps(per, "virtualbox", true).map((x) => x.state);
    expect(s({ a: "ready", b: "failed" })).toEqual(["done", "done", "done", "failed", "todo"]);
    expect(s({ a: "booting", b: "failed" })).toEqual(["done", "done", "failed", "todo", "todo"]);
    expect(s({ b: "failed" })).toEqual(["done", "done", "failed", "todo", "todo"]);
  });
});
