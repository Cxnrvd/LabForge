import type { HealthStatus } from "@/lib/api/client";

export const STATUS_LABEL: Record<HealthStatus, string> = {
  healthy: "Healthy",
  failing: "Failing",
  slow: "Slow",
  running: "Running",
};

/** "02:04" for today, otherwise "10 Dec, 02:04". */
export function whenShort(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "";
  const d = new Date(iso);
  const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  if (d.toDateString() === now.toDateString()) return hm;
  return `${d.getDate()} ${d.toLocaleDateString("en-GB", { month: "short" })}, ${hm}`;
}

/** "6 min", "45 s", "1 h 5 min". */
export function span(seconds: number): string {
  if (seconds < 60) return `${Math.max(1, Math.round(seconds))} s`;
  const m = Math.round(seconds / 60);
  if (m < 60) return `${m} min`;
  return `${Math.floor(m / 60)} h ${m % 60} min`;
}
