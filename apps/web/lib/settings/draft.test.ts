import { describe, expect, it } from "vitest";

import type { AppSettings } from "@/lib/api/client";
import {
  countChanges,
  draftFromSettings,
  firstNodeAddress,
  resetFallback,
  resetRow,
  rowLogin,
  rowSource,
  setRowLogin,
  toUpdate,
} from "./draft";

const BUILTIN = { attacker: { username: "kali", password: "kali" } };
const settings: AppSettings = {
  profile_name: "Ada",
  profile_initials: null,
  workspace_name: "Home lab",
  network_defaults: {
    provider: "docker",
    cidr: "192.168.56.0/24",
    gateway: "192.168.56.1",
    dns: ["1.1.1.1", "9.9.9.9"],
    subnet_size: 24,
    first_host: 10,
  },
  credential_defaults: {
    fallback: { username: "vagrant", password: "vagrant" },
    by_type: {},
    generate_strong: false,
  },
  builtin_network_defaults: {
    provider: "docker",
    cidr: "192.168.56.0/24",
    gateway: "192.168.56.1",
    dns: ["1.1.1.1", "9.9.9.9"],
    subnet_size: 24,
    first_host: 10,
  },
  builtin_fallback: { username: "vagrant", password: "vagrant" },
  builtin_by_type: BUILTIN,
  nvd_key_set: false,
  untouched: false,
  created_at: "",
  updated_at: "",
};

describe("settings draft", () => {
  it("starts clean", () => {
    expect(countChanges(draftFromSettings(settings), settings)).toBe(0);
  });

  it("counts each edit once and ignores DNS spacing", () => {
    let d = draftFromSettings(settings);
    d = {
      ...d,
      profile_name: "Grace",
      dns: "1.1.1.1,9.9.9.9",
      cidr: "10.0.0.0/24",
    };
    expect(countChanges(d, settings)).toBe(2);
  });

  it("labels rows custom, built-in or fallback, and follows the fallback", () => {
    let d = draftFromSettings(settings);
    expect(rowSource("attacker", d, BUILTIN)).toBe("builtin");
    expect(rowSource("server", d, BUILTIN)).toBe("fallback");
    d = { ...d, fallback: { username: "lab", password: "lab" } };
    expect(rowLogin("server", d, BUILTIN)).toEqual({
      username: "lab",
      password: "lab",
    });
    d = setRowLogin(d, "server", { username: "root", password: "x" });
    expect(rowSource("server", d, BUILTIN)).toBe("custom");
  });

  it("reset on a custom row returns to the built-in value, else the fallback", () => {
    let d = setRowLogin(draftFromSettings(settings), "attacker", {
      username: "a",
      password: "b",
    });
    d = resetRow(d, "attacker");
    expect(rowLogin("attacker", d, BUILTIN)).toEqual({
      username: "kali",
      password: "kali",
    });
    d = resetRow(
      setRowLogin(d, "server", { username: "a", password: "b" }),
      "server",
    );
    expect(rowLogin("server", d, BUILTIN)).toEqual(d.fallback);
  });

  it("reset on the fallback row restores vagrant / vagrant", () => {
    const d = resetFallback(
      {
        ...draftFromSettings(settings),
        fallback: { username: "x", password: "y" },
      },
      settings,
    );
    expect(d.fallback).toEqual({ username: "vagrant", password: "vagrant" });
  });

  it("only sends an NVD key when one was typed or cleared", () => {
    const d = draftFromSettings(settings);
    expect(toUpdate(d).nvd_api_key).toBeUndefined();
    expect(toUpdate({ ...d, nvd_input: "abc" }).nvd_api_key).toBe("abc");
    expect(toUpdate({ ...d, nvd_clear: true }).nvd_api_key).toBe("");
    expect(
      toUpdate({ ...d, profile_initials: " " }).profile_initials,
    ).toBeNull();
  });

  it("previews the first node address", () => {
    expect(firstNodeAddress("192.168.56.0/24", "10")).toBe("192.168.56.10");
    expect(firstNodeAddress("10.20.30.77/16", "10")).toBe("10.20.0.10");
    expect(firstNodeAddress("nope", "10")).toBeNull();
  });
});
