import { describe, expect, it } from "vitest";

import {
  BUILTIN_BY_TYPE,
  BUILTIN_FALLBACK,
  resolveDefaultCreds,
  type WorkspaceDefaults,
} from "./defaults";

const settings = (
  by_type: WorkspaceDefaults["credential_defaults"]["by_type"],
  fallback = BUILTIN_FALLBACK,
): WorkspaceDefaults => ({
  network_defaults: {
    provider: "docker",
    cidr: "192.168.56.0/24",
    gateway: "192.168.56.1",
    dns: [],
    subnet_size: 24,
    first_host: 10,
  },
  credential_defaults: { fallback, by_type, generate_strong: false },
  builtin_by_type: BUILTIN_BY_TYPE,
  builtin_fallback: BUILTIN_FALLBACK,
});

describe("resolveDefaultCreds", () => {
  it("falls back to vagrant before settings load", () => {
    expect(resolveDefaultCreds("server")).toEqual({
      username: "vagrant",
      password: "vagrant",
    });
    expect(resolveDefaultCreds("attacker")).toEqual({
      username: "kali",
      password: "kali",
    });
  });

  it("prefers custom, then built-in, then the saved fallback", () => {
    const s = settings(
      { firewall: { username: "admin", password: "pfsense" } },
      { username: "lab", password: "lab" },
    );
    expect(resolveDefaultCreds("firewall", s).password).toBe("pfsense");
    expect(resolveDefaultCreds("camera", s).username).toBe("admin");
    expect(resolveDefaultCreds("server", s)).toEqual({
      username: "lab",
      password: "lab",
    });
  });
});
