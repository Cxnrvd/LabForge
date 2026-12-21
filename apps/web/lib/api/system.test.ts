import { describe, expect, it } from "vitest";

import { aboutSchema, fitSchema, formatGb } from "./system";

describe("system api", () => {
  it("formats memory in whole or half gigabytes", () => {
    expect(formatGb(16384)).toBe("16 GB");
    expect(formatGb(1536)).toBe("1.5 GB");
  });

  it("accepts the about answer and keeps the not-built flag", () => {
    const about = aboutSchema.parse({
      version: "0.1.0",
      python: "3.12.1",
      platform: "Linux 6 (x86_64)",
      workspace_root: "/data/ws",
      update_check: { built: false, reason: "No internet." },
    });
    expect(about.update_check.built).toBe(false);
  });

  it("accepts a fit answer with a template that needs more memory", () => {
    const fit = fitSchema.parse({
      cpu: { model: null, cores: 4 },
      ram_total_mb: 8192,
      disk_free_gb: 40,
      typical_machine_mb: 1536,
      max_machines: 4,
      templates: [{ id: "a", name: "A", machines: 6, ram_mb: 9000, disk_gb: 4, fits: false, reason: "memory" }],
    });
    expect(fit.templates[0]?.reason).toBe("memory");
    expect(() => fitSchema.parse({ ...fit, templates: [{ ...fit.templates[0], reason: "cpu" }] })).toThrow();
  });
});
