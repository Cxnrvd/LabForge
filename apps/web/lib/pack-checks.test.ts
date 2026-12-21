import { describe, expect, it } from "vitest";

import type { PackVerifyResults } from "@/lib/api/client";
import { clock, formatMs, health, rowsFor, tally, triesText } from "./pack-checks";

const verify: PackVerifyResults = {
  ran_at: "2026-12-11T14:01:00+00:00",
  hosts: {
    web01: {
      status: "failed",
      error: null,
      checks: [
        { pack: "apache", check: "Port 80 answers", status: "ok", detail: "port 80 open", ms: 400, tries: 1 },
        { pack: "apache", check: "CGI", status: "fail", detail: "HTTP 404", ms: 3200, tries: 3 },
        { pack: "mail", check: "Inbox", status: "ok", detail: "" },
      ],
    },
  },
};

describe("pack checks", () => {
  it("formats time, duration and tries", () => {
    expect(formatMs(400)).toBe("0.4 s");
    expect(formatMs(12_400)).toBe("12 s");
    expect(formatMs(null)).toBe("n/a");
    expect(triesText(3)).toBe("3 times, 1 s apart");
    expect(triesText(1)).toBe("Once");
    expect(clock(undefined)).toBe("n/a");
    expect(clock("nonsense")).toBe("n/a");
  });
  it("takes a pack's rows from its host's results", () => {
    const rows = rowsFor({ pack_id: "apache", checks: 2 }, verify, "web01", { running: false, blocked: false });
    expect(rows.map((r) => [r.name, r.state])).toEqual([["Port 80 answers", "passing"], ["CGI", "failing"]]);
    expect(tally(rows)).toEqual({ passing: 1, total: 2 });
  });
  it("shows running and blocked over the old results", () => {
    expect(rowsFor({ pack_id: "apache", checks: 2 }, verify, "web01", { running: true, blocked: false }).every((r) => r.state === "running")).toBe(true);
    expect(rowsFor({ pack_id: "apache", checks: 2 }, verify, "web01", { running: false, blocked: true }).every((r) => r.state === "blocked")).toBe(true);
    expect(rowsFor({ pack_id: "apache", checks: 2, check_names: ["Port 80 answers", "CGI"] }, null, "web01", { running: false, blocked: false }).map((r) => r.state)).toEqual(["never", "never"]);
  });
  it("names the health", () => {
    expect(health({ running: true, ran: true, failing: 0 })).toBe("checking");
    expect(health({ running: false, ran: false, failing: 0 })).toBe("never");
    expect(health({ running: false, ran: true, failing: 2 })).toBe("partial");
    expect(health({ running: false, ran: true, failing: 0 })).toBe("healthy");
  });
});
