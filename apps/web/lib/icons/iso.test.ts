import { NodeType } from "@labforge/schema";
import { describe, expect, it } from "vitest";

import { ISO_BY_NODE_TYPE, pickIsoSymbol, pickOsChip } from "./iso";

describe("iso icon mapping", () => {
  it("maps every real node type", () => {
    for (const t of NodeType.options) expect(ISO_BY_NODE_TYPE[t]).toBeTruthy();
    expect(Object.keys(ISO_BY_NODE_TYPE)).toHaveLength(12);
  });

  it("uses roles for visual variants without changing the type", () => {
    expect(pickIsoSymbol("server", ["splunk@9.4"])).toBe("siem");
    expect(pickIsoSymbol("server", ["wazuh"])).toBe("xdr");
    expect(pickIsoSymbol("server", ["nginx"])).toBe("webserver");
    expect(pickIsoSymbol("server", [])).toBe("server");
    expect(pickIsoSymbol("database", ["splunk"])).toBe("db");
    expect(pickIsoSymbol("server", ["nginx"], "Proxy")).toBe("proxy");
    expect(pickIsoSymbol("workstation", [], "Laptop")).toBe("laptop");
    expect(pickIsoSymbol("router", ["hostapd"], "Access point")).toBe("ap");
  });

  it("returns a chip only when one exists", () => {
    expect(pickOsChip("kali_rolling")).toBe("kali");
    expect(pickOsChip("windows_10")).toBeNull();
  });
});
