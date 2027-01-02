import { parseServerTime } from "@/lib/utils/time";
import type { LabConfig } from "@labforge/schema";
import { pickIsoSymbol, type IsoSymbol } from "@/lib/icons/iso";

/** The list of labs. Fails when the engine does not answer, so a page never shows that as "no labs". */
export async function fetchLabs<T>(): Promise<T[]> {
  const r = await fetch("/api/v1/labs");
  const body: unknown = r.ok ? await r.json() : null;
  if (!Array.isArray(body)) throw new Error(`The engine answered ${r.status}`);
  return body as T[];
}

export type LabBucket = "running" | "provisioning" | "halted" | "failed";

/** Group the API's lab status words into the four buckets the UI filters on. */
export function labBucket(status: string): LabBucket {
  const s = status.toLowerCase();
  if (s === "running" || s === "partial") return "running";
  if (s === "failed" || s === "aborted" || s === "error") return "failed";
  if (s === "provisioning" || s === "building" || s === "pending" || s === "starting") return "provisioning";
  return "halted";
}

/** Up to `max` distinct isometric symbols for the lab's node types, most common first. */
export function thumbnailSymbols(topology: LabConfig | undefined, max = 4): IsoSymbol[] {
  if (!topology) return [];
  const counts = new Map<IsoSymbol, number>();
  for (const n of topology.nodes) {
    const sym = pickIsoSymbol(n.type, n.config.roles, n.label ?? n.config.hostname);
    counts.set(sym, (counts.get(sym) ?? 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, max).map(([s]) => s);
}

/** "just now" or "5m ago" — never "just now ago". */
export function timeAgo(iso: string): string {
  const s = timeSince(iso);
  if (!s) return "";
  return s === "just now" ? s : `${s} ago`;
}

export function timeSince(iso: string): string {
  const t = parseServerTime(iso);
  if (!Number.isFinite(t)) return "";
  const m = Math.floor(Math.max(0, Date.now() - t) / 60_000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ${String(m % 60).padStart(2, "0")}m`;
  return `${Math.floor(h / 24)}d ${String(h % 24).padStart(2, "0")}h`;
}

/** Which filter group a lab belongs to on the labs list. A paused lab is neither running nor stopped. */
export type LabGroup = "running" | "paused" | "halted" | "failed";

export function labGroup(status: string): LabGroup {
  if (status.toLowerCase() === "paused") return "paused";
  const b = labBucket(status);
  return b === "provisioning" ? "running" : b;
}

/** What the main button on a lab row says. Running and building labs open the monitor instead. */
export function labRowAction(status: string): "Open" | "Resume" | "Retry" | "Start" {
  const g = labGroup(status);
  if (g === "running") return "Open";
  if (g === "paused") return "Resume";
  return g === "failed" ? "Retry" : "Start";
}
