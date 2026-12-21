import { describe, expect, it } from "vitest";
import { blankScenario, clock, formatOffset, newStep, parseClock, parseOffset, position, rulerLength, sortSteps } from "./scenario-editor";

describe("scenario editor times", () => {
  it("round-trips offsets", () => {
    for (const s of [0, 5, 60, 90, 3600, 3725]) expect(parseOffset(formatOffset(s))).toBe(s);
    expect(formatOffset(90)).toBe("+1m30s");
    expect(parseOffset("later")).toBeNull();
    expect(parseOffset("+")).toBeNull();
  });
  it("shows and reads clock times", () => {
    expect(clock(95)).toBe("01:35");
    expect(parseClock("1:35")).toBe(95);
    expect(parseClock("45")).toBe(45);
    expect(parseClock("x")).toBeNull();
  });
});

describe("steps", () => {
  it("builds steps with the fields the file format needs", () => {
    expect(newStep("exec", 30, "victim")).toMatchObject({ at: "+30s", host: "victim", do: "exec", with: { command: "true" } });
    expect(newStep("inject", 0, "victim").host).toBeNull();
    expect(Object.keys(newStep("send_mail", 0, "mail").with)).toEqual(["server", "to", "subject"]);
    expect(newStep("verify", 0, "a").with).toEqual({});
  });
  it("keeps steps in time order and places them on the ruler", () => {
    const s = sortSteps([newStep("exec", 120, "a"), newStep("exec", 10, "a")]);
    expect(s.map((x) => x.at)).toEqual(["+10s", "+2m"]);
    expect(rulerLength(s)).toBe(360);
    expect(position("+3m", 360)).toBe(50);
    expect(blankScenario().steps).toHaveLength(1);
  });
});
