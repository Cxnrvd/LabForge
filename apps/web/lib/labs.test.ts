import { describe, expect, it } from "vitest";

import { labGroup, labRowAction } from "@/lib/labs";

describe("labGroup", () => {
  it("keeps a paused lab out of running and stopped", () => {
    expect(labGroup("paused")).toBe("paused");
    expect(labGroup("Paused")).toBe("paused");
  });
  it("groups building labs with running ones", () => {
    expect(labGroup("running")).toBe("running");
    expect(labGroup("building")).toBe("running");
    expect(labGroup("partial")).toBe("running");
  });
  it("keeps stopped and failed labs apart", () => {
    expect(labGroup("stopped")).toBe("halted");
    expect(labGroup("failed")).toBe("failed");
  });
});

describe("labRowAction", () => {
  it("says what the button really does", () => {
    expect(labRowAction("running")).toBe("Open");
    expect(labRowAction("paused")).toBe("Resume");
    expect(labRowAction("failed")).toBe("Retry");
    expect(labRowAction("stopped")).toBe("Start");
  });
});
