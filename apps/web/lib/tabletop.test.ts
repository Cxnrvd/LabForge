import { describe, expect, it } from "vitest";

import type { Tabletop } from "@/lib/api/client";
import { draftProblem, minutesText, moveId, runView, toDraft, utcClock } from "@/lib/tabletop";

const t: Tabletop = {
  id: "abc",
  title: "x",
  description: "",
  prompts: [],
  created: 0,
  messages: [
    { id: "a", title: "A", body: "", at: 0 },
    { id: "b", title: "B", body: "", at: 60 },
    { id: "c", title: "C", body: "", at: 120 },
  ],
  run: { status: "running", started: 1000, ended: null, sent: [{ message: "b", at: 1100 }], decisions: [] },
};

describe("minutesText", () => {
  it("writes whole minutes plainly and the rest as mm:ss", () => {
    expect(minutesText(300)).toBe("5");
    expect(minutesText(330)).toBe("5:30");
    expect(minutesText(0)).toBe("0");
  });
});

describe("draftProblem", () => {
  it("asks for a title, titled messages and a good time", () => {
    expect(draftProblem("", [{ title: "a", body: "", at: "0" }])).toMatch(/title/);
    expect(draftProblem("x", [{ title: " ", body: "", at: "0" }])).toMatch(/Message 1 needs a title/);
    expect(draftProblem("x", [{ title: "a", body: "", at: "soon" }])).toMatch(/Message 1: use minutes/);
    expect(draftProblem("x", [{ title: "a", body: "", at: "5:30" }])).toBeNull();
  });
});

describe("toDraft", () => {
  it("turns minutes into seconds, trims, and keeps known ids", () => {
    const d = toDraft(" T ", " d ", "one\n\n two \n", [{ id: "a", title: " A ", body: " b ", at: "2" }, { title: "B", body: "", at: "0:30" }]);
    expect(d.title).toBe("T");
    expect(d.prompts).toEqual(["one", "two"]);
    expect(d.messages).toEqual([{ id: "a", title: "A", body: "b", at: 120 }, { title: "B", body: "", at: 30 }]);
  });
});

describe("runView", () => {
  it("shows the last message sent and queues the rest in order", () => {
    const v = runView(t);
    expect(v.current?.id).toBe("b");
    expect(v.queue.map((m) => m.id)).toEqual(["a", "c"]);
    expect(v.sent).toBe(1);
  });
  it("has no current message before anything is sent", () => {
    expect(runView({ ...t, run: null }).current).toBeNull();
  });
});

describe("moveId and utcClock", () => {
  it("moves within bounds only", () => {
    expect(moveId(["a", "b", "c"], "b", -1)).toEqual(["b", "a", "c"]);
    expect(moveId(["a", "b", "c"], "a", -1)).toEqual(["a", "b", "c"]);
    expect(moveId(["a", "b", "c"], "c", 1)).toEqual(["a", "b", "c"]);
  });
  it("writes UTC hours and minutes", () => {
    expect(utcClock(Date.UTC(2026, 0, 1, 9, 5) / 1000)).toBe("09:05");
  });
});
