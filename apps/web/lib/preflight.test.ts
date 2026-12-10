import { describe, expect, it } from "vitest";

import { providerProblem } from "./preflight";

type Data = Parameters<typeof providerProblem>[0];

const base = {
  docker_available: true,
  docker_daemon: true,
  compose_version: "2.30.0",
  compose_supported: true,
  vagrant_available: true,
  default_provider: "virtualbox",
  provider_problem: null,
  provider_warnings: [],
} as unknown as Data;

describe("providerProblem", () => {
  it("keeps VirtualBox/VMware problems off the canvas but shows them at Launch", () => {
    const data = { ...base, provider_problem: { message: "VirtualBox is not installed" } } as unknown as Data;
    expect(providerProblem(data, "virtualbox", { atLaunch: false })).toBeNull();
    expect(providerProblem(data, "virtualbox")?.message).toContain("VirtualBox is not installed");
  });

  it("keeps a missing Vagrant off the canvas but shows it at Launch", () => {
    const data = { ...base, vagrant_available: false } as unknown as Data;
    expect(providerProblem(data, "virtualbox", { atLaunch: false })).toBeNull();
    expect(providerProblem(data, "virtualbox")?.tone).toBe("destructive");
  });

  it("still shows a missing Docker on the canvas", () => {
    const data = { ...base, docker_available: false } as unknown as Data;
    expect(providerProblem(data, "docker", { atLaunch: false })?.tone).toBe("destructive");
  });
});
