import { describe, expect, it } from "vitest";

import type { CveCoverage } from "@/lib/api/client";
import { buildSteps, filterCves, NO_CVE_FILTERS, severityOf } from "./cves";

const row = (id: string, coverage: CveCoverage["coverage"], title = id): CveCoverage => ({ cve_id: id, title, coverage, packs: [], templates: [] });

describe("cves", () => {
  it("bands scores like the design", () => {
    expect([10, 9, 7.5, 4, 3.9].map(severityOf)).toEqual(["critical", "critical", "high", "medium", "low"]);
    expect(severityOf(undefined)).toBeNull();
  });
  const rows = [row("CVE-1", "real", "Apache path"), row("CVE-2", "none", "Spring"), row("CVE-3", "notes")];
  const scores = { "CVE-1": 7.5, "CVE-2": 9.8 };
  it("splits curated and stubs by whether a pack exists", () => {
    expect(filterCves(rows, { ...NO_CVE_FILTERS, tab: "curated" }, scores, new Set()).map((c) => c.cve_id)).toEqual(["CVE-1", "CVE-3"]);
    expect(filterCves(rows, { ...NO_CVE_FILTERS, tab: "stubs" }, scores, new Set()).map((c) => c.cve_id)).toEqual(["CVE-2"]);
  });
  it("filters by severity, search and pins", () => {
    expect(filterCves(rows, { ...NO_CVE_FILTERS, severity: "critical" }, scores, new Set()).map((c) => c.cve_id)).toEqual(["CVE-2"]);
    expect(filterCves(rows, { ...NO_CVE_FILTERS, query: "apache" }, scores, new Set()).map((c) => c.cve_id)).toEqual(["CVE-1"]);
    expect(filterCves(rows, { ...NO_CVE_FILTERS, tab: "pinned" }, scores, new Set(["CVE-3"])).map((c) => c.cve_id)).toEqual(["CVE-3"]);
  });
  it("turns a description into steps", () => {
    expect(buildSteps("Installs it. Opens the door.  ")).toEqual(["Installs it.", "Opens the door."]);
  });
});

describe("productNames", () => {
  it("reads vendor and product out of a cpe and drops repeats", async () => {
    const { productNames } = await import("./cves");
    expect(productNames(["cpe:2.3:a:openssl:openssl:1.0.1:*", "cpe:2.3:a:openssl:openssl:1.0.2:*", "cpe:2.3:a:apache:http_server:2.4.49"])).toEqual(["openssl", "apache http server"]);
  });
});
