import { describe, expect, it } from "vitest";

import type { FirewallMachine } from "@/lib/api/client";
import { ruleSentence } from "./rules";

const m = (over: Partial<FirewallMachine>): FirewallMachine => ({
  id: "a", hostname: "web01", state: "enforced", accepts: [], blocks: [], nothing_allowed: false, ...over,
});

describe("ruleSentence", () => {
  it("lists what is accepted and blocked", () => {
    expect(ruleSentence(m({ accepts: [{ what: "tcp/80", from: ["kali", "ws01"] }], blocks: [{ what: "tcp/22", from: ["kali"] }] }))).toBe(
      "Accepts: tcp/80 from kali, ws01. Blocks: tcp/22 from kali. Everything else from the lab: blocked.",
    );
  });
  it("says so when nothing is allowed, and for attackers and unenforced labs", () => {
    expect(ruleSentence(m({ nothing_allowed: true }))).toBe("Nothing is allowed in from the lab.");
    expect(ruleSentence(m({ state: "open" }))).toContain("Attacker machines stay open");
    expect(ruleSentence(m({ state: "off" }))).toBe("Not enforced.");
  });
});
