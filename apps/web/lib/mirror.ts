import type { ArtifactVerify, PackArtifactRow } from "@/lib/api/client";

export type MirrorState = "verified" | "mirrored" | "missing" | "mismatch" | "unpinned";

/** The state shown in the table: a hash check beats the cheap size check. */
export function mirrorState(row: PackArtifactRow, verified: ArtifactVerify | undefined): MirrorState {
  if (!row.in_lock) return "unpinned";
  if (verified) {
    if (verified.status === "ok") return "verified";
    if (verified.status === "mismatch") return "mismatch";
    if (verified.status === "missing") return "missing";
  }
  if (row.mirrored) return "mirrored";
  return row.on_disk ? "mismatch" : "missing";
}

export const STATE_LABEL: Record<MirrorState, string> = {
  verified: "Hash matches",
  mirrored: "In mirror",
  missing: "Not downloaded",
  mismatch: "Hash mismatch",
  unpinned: "Not pinned",
};

export function fmtBytes(n: number | null | undefined): string {
  if (n == null) return "unknown";
  if (n >= 1024 ** 3) return `${(n / 1024 ** 3).toFixed(1)} GB`;
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

/** sha256 3b9f0a…c41e */
export function shortHash(sha: string | null): string {
  return sha ? `sha256 ${sha.slice(0, 6)}…${sha.slice(-4)}` : "not pinned";
}

/** Share of the disk the mirror uses, for the bar: used / (used + free). */
export function mirrorFraction(used: number, free: number): number {
  const total = used + free;
  return total > 0 ? used / total : 0;
}

export const KIND_LABEL: Record<PackArtifactRow["kind"], string> = { box: "Vagrant box", archive: "Archive", file: "File" };
