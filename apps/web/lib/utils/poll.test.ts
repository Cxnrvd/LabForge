import { describe, expect, it } from "vitest";

import { pollUnlessGone } from "@/lib/utils/poll";

describe("pollUnlessGone", () => {
  it("keeps asking after an error that can pass", () => {
    expect(pollUnlessGone(null, 3000)).toBe(3000);
    expect(pollUnlessGone(new TypeError("fetch failed"), 3000)).toBe(3000);
    expect(pollUnlessGone({ detail: "500 Internal Server Error", code: "request_failed" }, 3000)).toBe(3000);
  });
  it("stops when the lab was deleted", () => {
    expect(pollUnlessGone({ detail: "Lab 4 not found", code: "not_found" }, 3000)).toBe(false);
    expect(pollUnlessGone({ detail: "Lab has no workspace recorded", code: "no_workspace" }, 3000)).toBe(false);
  });
});
