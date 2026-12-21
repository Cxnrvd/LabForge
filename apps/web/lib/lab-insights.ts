import type { LabInsight } from "@/lib/api/client";

export interface InsightChip {
  tone: "warn" | "err";
  text: string;
}

/** "Windows eval expires in 9 days" (warn) or "Expired" (err); nothing while there is plenty of time. */
export function expiryChip(e: LabInsight["eval_expiry"]): InsightChip | null {
  if (!e || !e.show) return null;
  if (e.expired) return { tone: "err", text: "Expired" };
  return {
    tone: "warn",
    text: `Windows eval expires in ${e.days_left} ${e.days_left === 1 ? "day" : "days"}`,
  };
}

/** "Pauses in 12 min", or "Pauses soon" when it is due now. */
export function idleChip(minutes: number | null): string | null {
  if (minutes === null) return null;
  return minutes <= 0 ? "Pauses soon" : `Pauses in ${minutes} min`;
}

/** Names the machines on a Windows evaluation, for the lab detail callout. */
export function expiryMachines(e: NonNullable<LabInsight["eval_expiry"]>): string {
  const names = e.machines.map((m) => m.hostname);
  if (names.length <= 2) return names.join(" and ");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}
