import { describe, expect, it } from "vitest";

import { effectiveNodeState, nodeActions, stateWord } from "./node-actions";

describe("nodeActions", () => {
  it("lets a running machine be paused or stopped", () => {
    expect(nodeActions("running")).toEqual(["pause", "stop"]);
    expect(nodeActions("unhealthy")).toEqual(["pause", "stop"]);
  });
  it("lets a frozen machine be resumed or stopped, not started", () => {
    expect(nodeActions("paused")).toEqual(["resume", "stop"]);
    expect(nodeActions("suspended")).toEqual(["resume", "stop"]);
  });
  it("lets anything else be started", () => {
    for (const s of ["exited", "stopped", "poweroff", "unknown", "created"]) expect(nodeActions(s)).toEqual(["start"]);
  });
});

describe("effectiveNodeState / stateWord", () => {
  it("a stopped lab overrides a stale heartbeat", () => {
    expect(effectiveNodeState("running", "stopped")).toBe("stopped");
    expect(effectiveNodeState("running", "running")).toBe("running");
    expect(effectiveNodeState("running", "paused")).toBe("paused");
    expect(effectiveNodeState("unhealthy", "partial")).toBe("unhealthy");
  });
  it("uses plain words", () => {
    expect(stateWord("exited")).toBe("Stopped");
    expect(stateWord("paused")).toBe("Paused");
    expect(stateWord("running")).toBe("Running");
  });
});
