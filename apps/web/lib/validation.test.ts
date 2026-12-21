import { describe, expect, it } from "vitest";

import type { ValidationIssue } from "@labforge/schema";
import { gb, issueSummary, machinesHint, orderIssues } from "./validation";

const issue = (severity: "error" | "warning", message: string): ValidationIssue => ({ node_id: null, edge_id: null, field: null, message, severity });

describe("validation helpers", () => {
  it("puts errors before warnings and keeps order inside each", () => {
    const out = orderIssues([issue("warning", "a"), issue("error", "b"), issue("warning", "c"), issue("error", "d")]);
    expect(out.map((i) => i.message)).toEqual(["b", "d", "a", "c"]);
  });
  it("names machines for the provider", () => {
    expect(machinesHint("docker", 1)).toBe("1 container");
    expect(machinesHint("virtualbox", 5)).toBe("5 VMs");
    expect(machinesHint("virtualbox", 0)).toBe("None yet");
  });
  it("counts and sizes", () => {
    expect(issueSummary(1, 2)).toBe("1 error, 2 warnings");
    expect(gb(13312)).toBe("13 GB");
    expect(gb(4608)).toBe("4.5 GB");
  });
});
