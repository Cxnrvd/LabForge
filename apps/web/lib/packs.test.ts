import { describe, expect, it } from "vitest";

import type { PackSummary } from "@/lib/api/client";
import { NO_FILTERS, filterPacks, isFiltered, summaryLine, tacticsOf, toFidelity } from "@/lib/packs";

function pack(over: Partial<PackSummary>): PackSummary {
  return {
    id: "apache-2.4.49",
    version: "1.2.0",
    kind: "cve",
    title: "Apache HTTP Server 2.4.49",
    description: "",
    cves: ["CVE-2021-41773"],
    fidelity: "real",
    extends: "apache-2.4",
    platforms: { docker: true, linux: null, windows: null },
    params: {},
    fixed: {},
    exposes: [],
    attack_tags: [{ tactic: "initial-access", technique: "T1190", note: null }],
    telemetry: [],
    checks: 4,
    notes: "",
    tags: ["web"],
    ...over,
  };
}

const PACKS = [
  pack({}),
  pack({ id: "win-baseline", title: "Windows IR logging baseline", kind: "baseline", cves: [], fidelity: "equivalent", checks: 0, platforms: { docker: false, linux: null, windows: [] }, attack_tags: [{ tactic: "defense-evasion", technique: null, note: null }], tags: [] }),
  pack({ id: "notes-only", title: "Notes", kind: "misconfig", cves: [], fidelity: "notes-only", checks: 0, attack_tags: [], tags: [] }),
];

describe("packs helpers", () => {
  it("groups the two weaker fidelities as evidence", () => {
    expect(toFidelity("artifacts-only")).toBe("evidence");
    expect(toFidelity("notes-only")).toBe("evidence");
    expect(toFidelity("real")).toBe("real");
  });

  it("summarises the library by fidelity", () => {
    expect(summaryLine(PACKS)).toBe("3 packs · 1 real · 1 equivalent · 1 evidence only");
    expect(summaryLine([PACKS[0]!])).toBe("1 pack · 1 real");
  });

  it("filters by search, kind, platform, fidelity, tactic and checks", () => {
    expect(filterPacks(PACKS, { ...NO_FILTERS, query: "cve-2021" }).map((p) => p.id)).toEqual(["apache-2.4.49"]);
    expect(filterPacks(PACKS, { ...NO_FILTERS, kind: "baseline" }).map((p) => p.id)).toEqual(["win-baseline"]);
    expect(filterPacks(PACKS, { ...NO_FILTERS, platform: "windows" }).map((p) => p.id)).toEqual(["win-baseline"]);
    expect(filterPacks(PACKS, { ...NO_FILTERS, fidelity: "evidence" }).map((p) => p.id)).toEqual(["notes-only"]);
    expect(filterPacks(PACKS, { ...NO_FILTERS, tactic: "evasion" }).map((p) => p.id)).toEqual(["win-baseline"]);
    expect(filterPacks(PACKS, { ...NO_FILTERS, hasChecks: true }).map((p) => p.id)).toEqual(["apache-2.4.49"]);
  });

  it("knows when any filter is active", () => {
    expect(isFiltered(NO_FILTERS)).toBe(false);
    expect(isFiltered({ ...NO_FILTERS, query: " x " })).toBe(true);
    expect(isFiltered({ ...NO_FILTERS, hasChecks: true })).toBe(true);
  });

  it("maps ATT&CK tag names onto tactics in kill-chain order", () => {
    expect(tacticsOf(PACKS[0]!).map((t) => t.id)).toEqual(["initial"]);
    expect(tacticsOf(PACKS[2]!)).toEqual([]);
  });
});

import { describeCheck } from "@/lib/packs";

describe("describeCheck", () => {
  it("describes each check type in one line", () => {
    expect(describeCheck({ type: "tcp", port: 80 })).toEqual({ kind: "tcp", name: "tcp port 80 answers", target: "tcp port 80 answers" });
    expect(describeCheck({ type: "http", name: "CGI", url: "http://localhost/x", expect_body_regex: "root:" }).target).toBe("http GET http://localhost/x matches root:");
    expect(describeCheck({ type: "http", url: "http://localhost/", expect_status: 200 }).target).toBe("http GET http://localhost/ returns 200");
    expect(describeCheck({ type: "file", path: "/etc/passwd" }).target).toBe("file /etc/passwd exists");
    expect(describeCheck({ type: "service", service: "apache2" }).target).toBe("service apache2 is running");
    expect(describeCheck({ type: "command", command: "id" }).kind).toBe("command");
  });
});

import { fillParams } from "@/lib/packs";

describe("fillParams", () => {
  const p = pack({ fixed: { version: "2.4.49" }, params: { port: { type: "int", description: "", default: 8080, values: [], default_from: null, items: {}, max_items: 0, required: false } } });
  it("uses the fixed value, then the default, then a readable placeholder", () => {
    expect(fillParams("httpd is {{ params.version }} on {{params.port}}", p)).toBe("httpd is 2.4.49 on 8080");
    expect(fillParams("user {{ params.admin }}", p)).toBe("user <admin>");
  });
});
