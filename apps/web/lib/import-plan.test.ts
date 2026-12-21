import { describe, expect, it } from "vitest";
import { cleanHost, clashSummary, inCidr, planImport, type ImportedMachine } from "./import-plan";

const m = (host: string, ip: string | null): ImportedMachine => ({ host, ip, type: "server", os: "ubuntu_2204", roles: [], needs_choice: false });
const alloc = (used: Set<string>) => { for (let i = 100; ; i++) if (!used.has(`10.10.0.${i}`)) return `10.10.0.${i}`; };

describe("import plan", () => {
  it("checks addresses against the network", () => {
    expect(inCidr("10.10.0.5", "10.10.0.0/24")).toBe(true);
    expect(inCidr("10.10.1.5", "10.10.0.0/24")).toBe(false);
    expect(inCidr("x", "10.10.0.0/24")).toBe(false);
  });
  it("cleans host names", () => {
    expect(cleanHost("my_web.01")).toBe("my-web-01");
    expect(cleanHost("___")).toBe("machine");
  });
  it("keeps free names and addresses, renumbers clashes", () => {
    const r = planImport([m("web01", "10.10.0.10"), m("db01", "10.10.0.20"), m("odd", "192.168.1.5"), m("web01", null)], ["web01"], ["10.10.0.10"], "10.10.0.0/24", alloc);
    const by = r.machines;
    expect(by[0]).toMatchObject({ finalHost: "web2", finalIp: "10.10.0.100", hostRenamed: true, ipRenumbered: true });
    expect(by[1]).toMatchObject({ finalHost: "db01", finalIp: "10.10.0.20" });
    expect(by[2]!.ipRenumbered).toBe(true);
    expect(by[3]!.finalHost).toBe("web3");
    expect(by[3]!.ipRenumbered).toBe(false);
    expect(new Set(by.map((x) => x.finalIp)).size).toBe(4);
    expect(r).toMatchObject({ renamed: 2, renumbered: 2 });
  });
  it("words the summary", () => {
    expect(clashSummary(4, 1, 3)).toBe("Added 4 machines. 3 IPs and 1 hostname were re-numbered.");
    expect(clashSummary(1, 0, 0)).toBe("Added 1 machine.");
  });
});
