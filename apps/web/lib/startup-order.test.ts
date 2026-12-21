import { describe, expect, it } from "vitest";
import { loopMessage, waves } from "./startup-order";

const n = (hostname: string, start_after: string[] = []) => ({ hostname, start_after });

describe("start order", () => {
  it("groups machines into waves", () => {
    const r = waves([n("dc01"), n("db01"), n("ws01", ["db01", "dc01"]), n("ws02", ["ws01"])]);
    expect(r.loop).toBeNull();
    expect(r.waves).toEqual([["dc01", "db01"], ["ws01"], ["ws02"]]);
  });
  it("finds a loop and describes it", () => {
    const r = waves([n("ws01", ["dc01"]), n("dc01", ["ws01"])]);
    expect(r.loop).toEqual(["ws01", "dc01", "ws01"]);
    expect(loopMessage(r.loop!)).toBe("Start order loops: ws01 waits for dc01 and dc01 waits for ws01. Remove one of them.");
  });
  it("ignores waits on unknown machines", () => {
    expect(waves([n("a", ["nobody"])]).waves).toEqual([["a"]]);
  });
});
