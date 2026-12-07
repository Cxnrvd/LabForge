import { describe, expect, it } from "vitest";

import { edgeProtocols, protocolsLabel, toggleProtocol } from "./edge-protocols";

describe("edge protocols", () => {
  it("lists the main protocol first and ignores duplicates", () => {
    expect(edgeProtocols({ protocol: "https", extra_protocols: ["ssh", "https"] })).toEqual(["https", "ssh"]);
    expect(edgeProtocols({ protocol: "tcp" })).toEqual(["tcp"]);
  });
  it("labels them together", () => {
    expect(protocolsLabel({ protocol: "https", extra_protocols: ["ssh", "rdp"] })).toBe("HTTPS + SSH + RDP");
  });
  it("adds a second protocol and keeps the first as the main one", () => {
    expect(toggleProtocol({ protocol: "https" }, "ssh")).toEqual({ protocol: "https", extra_protocols: ["ssh"] });
  });
  it("promotes the next protocol when the main one is removed", () => {
    expect(toggleProtocol({ protocol: "https", extra_protocols: ["ssh", "rdp"] }, "https")).toEqual({
      protocol: "ssh",
      extra_protocols: ["rdp"],
    });
  });
  it("never removes the last protocol", () => {
    expect(toggleProtocol({ protocol: "https", extra_protocols: [] }, "https")).toEqual({ protocol: "https", extra_protocols: [] });
  });
});
