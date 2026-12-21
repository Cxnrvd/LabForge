import type { BuildPhase, LabEvent, PackVerifyResults } from "@/lib/api/client";
import type { Step } from "@/components/ui/step-list";

const RANK: Record<BuildPhase, number> = { defined: 0, downloading: 1, importing: 1, booting: 2, network: 3, provisioning: 4, ready: 5, failed: -1 };

/** The build as five steps, from what each machine reports. The slowest machine sets the current step.
 *  A failed machine has lost its last stage, so the failure is placed at provisioning once any machine
 *  got that far, and at starting machines before that. */
export function buildSteps(perVm: Record<string, BuildPhase>, provider: string | undefined, failed: boolean): Step[] {
  const docker = provider === "docker";
  const titles = [
    "Create the network",
    docker ? "Pull images" : "Import boxes",
    docker ? "Start containers" : "Start machines",
    docker ? "Check health" : "Provision machines",
    "Run pack checks",
  ];
  const phases = Object.values(perVm);
  const toStop = (rank: number): number => (rank <= 0 ? 0 : rank === 1 ? 1 : rank <= 3 ? 2 : rank === 4 ? 3 : 4);
  const live = phases.filter((p) => p !== "failed");
  const slowest = live.length ? Math.min(...live.map((p) => RANK[p] ?? 0)) : 0;
  let stop = toStop(slowest);
  if (failed && phases.includes("failed")) {
    const furthest = live.length ? Math.max(...live.map((p) => RANK[p] ?? 0)) : 0;
    stop = Math.min(toStop(furthest), 3) >= 3 ? 3 : 2;
  }
  const done = phases.length > 0 && phases.every((p) => p === "ready");
  return titles.map((title, i) => ({
    id: String(i),
    title,
    state: done ? "done" : i < stop ? "done" : i === stop ? (failed ? "failed" : "current") : "todo",
  }));
}

/** "5 / 5" style counts of machines that are running out of all of them. */
export function machinesUp(states: readonly string[]): { up: number; total: number } {
  return { up: states.filter((s) => s === "running").length, total: states.length };
}

/** Checks passing across a result set: the tile on the Live tab. */
export function checkTally(verify: PackVerifyResults | null | undefined): { passing: number; total: number } | null {
  if (!verify) return null;
  const all = Object.values(verify.hosts).flatMap((h) => h.checks);
  return all.length ? { passing: all.filter((c) => c.status === "ok").length, total: all.length } : null;
}

/** "14:02" for an event time. */
export function eventClock(iso: string): string {
  const d = new Date(parseTime(iso));
  return Number.isNaN(d.getTime()) ? "n/a" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

/** Events per bucket over the last hour, for the sparkline. Oldest bucket first. */
export function eventSpark(events: readonly LabEvent[], now: number, buckets = 12): number[] {
  const out = new Array<number>(buckets).fill(0);
  const span = 3600_000 / buckets;
  for (const e of events) {
    const age = now - parseTime(e.at);
    if (age < 0 || age >= 3600_000) continue;
    out[buckets - 1 - Math.floor(age / span)]! += 1;
  }
  return out;
}

/** Read a dropped file as base64 (no data: prefix). */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error ?? new Error("Could not read the file"));
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.readAsDataURL(file);
  });
}

export const MAX_DROP_BYTES = 512 * 1024;
/** "Built 2 h 14 min ago", from the lab's creation time. Empty when it is not known. */
export function builtAgo(iso: string | undefined, now: number): string {
  const t = parseTime(iso);
  if (Number.isNaN(t)) return "";
  const min = Math.max(0, Math.floor((now - t) / 60_000));
  if (min < 1) return "Built just now";
  if (min < 60) return `Built ${min} min ago`;
  const h = Math.floor(min / 60);
  return h < 48 ? `Built ${h} h ${min % 60} min ago` : `Built ${Math.floor(h / 24)} days ago`;
}

/** The API stores times in UTC and sometimes leaves the zone off. Read those as UTC, not local time. */
export function parseTime(iso: string | null | undefined): number {
  if (!iso) return NaN;
  return Date.parse(/(Z|[+-]\d\d:?\d\d)$/.test(iso) ? iso : `${iso}Z`);
}
