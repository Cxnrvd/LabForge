import { describe, expect, it } from "vitest";

import type { PackArtifactRow } from "@/lib/api/client";
import { fmtBytes, mirrorFraction, mirrorState, shortHash } from "@/lib/mirror";

const row = (over: Partial<PackArtifactRow>): PackArtifactRow => ({
  name: "a.tar.gz", url: "https://x", size: 10, sha256: "3b9f0a0000000000000000000000000000000000000000000000000000c41e",
  kind: "archive", in_lock: true, mirrored: true, on_disk: true, used_by_packs: true, packs: [], ...over,
});

describe("mirror helpers", () => {
  it("lets a hash check override the size check", () => {
    expect(mirrorState(row({}), undefined)).toBe("mirrored");
    expect(mirrorState(row({}), { name: "a", status: "ok", sha256: "x" })).toBe("verified");
    expect(mirrorState(row({}), { name: "a", status: "mismatch", sha256: "x" })).toBe("mismatch");
    expect(mirrorState(row({ mirrored: false, on_disk: false }), undefined)).toBe("missing");
    expect(mirrorState(row({ mirrored: false, on_disk: true }), undefined)).toBe("mismatch");
    expect(mirrorState(row({ in_lock: false }), undefined)).toBe("unpinned");
  });
  it("formats sizes and hashes", () => {
    expect(fmtBytes(1.1 * 1024 ** 3)).toBe("1.1 GB");
    expect(fmtBytes(2 * 1024 ** 2)).toBe("2.0 MB");
    expect(fmtBytes(10)).toBe("1 KB");
    expect(fmtBytes(null)).toBe("unknown");
    expect(shortHash("3b9f0a0000000000000000000000000000000000000000000000000000c41e")).toBe("sha256 3b9f0a…c41e");
    expect(shortHash(null)).toBe("not pinned");
  });
  it("computes the bar fraction", () => {
    expect(mirrorFraction(25, 75)).toBe(0.25);
    expect(mirrorFraction(0, 0)).toBe(0);
  });
});
