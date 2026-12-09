import { describe, expect, it } from "vitest";

import { nodeActions } from "./node-actions";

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
