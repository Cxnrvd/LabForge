import { afterEach, describe, expect, it, vi } from "vitest";

import { fetchLabs, labGroup, labRowAction } from "@/lib/labs";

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

describe("fetchLabs", () => {
  afterEach(() => vi.unstubAllGlobals());
  const answer = (body: string, status: number) => vi.stubGlobal("fetch", async () => new Response(body, { status }));

  it("gives the list, also when it is empty", async () => {
    answer("[]", 200);
    expect(await fetchLabs()).toEqual([]);
  });

  it("fails instead of giving an empty list when the engine does not answer", async () => {
    answer("Internal Server Error", 500);
    await expect(fetchLabs()).rejects.toThrow("500");
    answer('{"detail":"no"}', 200);
    await expect(fetchLabs()).rejects.toThrow();
  });
});
