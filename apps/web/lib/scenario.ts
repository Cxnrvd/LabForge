import type { ScenarioRun, ScenarioStepStatus } from "@/lib/api/client";

/** Speeds the setup offers. The scale multiplies every wait: 0.5 runs twice as fast, 0 skips the waits. */
export const SPEEDS = [
  { value: "1", label: "Real time", scale: 1 },
  { value: "2", label: "2×", scale: 0.5 },
  { value: "5", label: "5×", scale: 0.2 },
  { value: "10", label: "10×", scale: 0.1 },
  { value: "0", label: "Rehearsal", scale: 0 },
] as const;

/** "T+00:07:42" for seconds into the run. */
export function clockT(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `T+${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** "12 min 30 s", "45 s", "1 h 05 min". */
export function span(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${s} s`;
  if (s < 3600) return s % 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${Math.floor(s / 60)} min`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")} min`;
}

/** The scenario's own length at a speed: "12 min 30 s at 2×" for 25 min. */
export function durationAt(seconds: number, speed: (typeof SPEEDS)[number]): string {
  if (speed.scale === 0) return "no waits";
  return `${span(seconds * speed.scale)}${speed.scale === 1 ? " at real time" : ` at ${speed.label}`}`;
}

/** Seconds of scenario time that have passed, allowing for a speed-up. Paused or finished runs stop at their last moment. */
export function elapsed(run: Pick<ScenarioRun, "started_at" | "finished_at" | "time_scale" | "status">, now: number): number {
  const start = Date.parse(run.started_at);
  const end = run.finished_at ? Date.parse(run.finished_at) : now;
  if (Number.isNaN(start)) return 0;
  const real = Math.max(0, (end - start) / 1000);
  return run.time_scale > 0 ? real / run.time_scale : real;
}

/** Index of the step the run is on now: the one running, else the first still waiting. */
export function currentStep(results: readonly { status: ScenarioStepStatus }[]): number {
  const running = results.findIndex((r) => r.status === "running");
  if (running >= 0) return running;
  return results.findIndex((r) => r.status === "pending");
}

/** "in 1:12" until the next step, from scenario seconds. */
export function countdown(secondsLeft: number): string {
  const s = Math.max(0, Math.ceil(secondsLeft));
  return `in ${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export const STEP_WORD: Record<ScenarioStepStatus, string> = {
  pending: "Waiting",
  running: "Running",
  ok: "Done",
  failed: "Failed",
  skipped: "Skipped",
};

/** Steps done out of all, for "Step 3 of 6". */
export function stepsDone(results: readonly { status: ScenarioStepStatus }[]): number {
  return results.filter((r) => r.status === "ok").length;
}

/** "2026-03-03T09:14" for a datetime-local input from an ISO time, and back. */
export function toLocalInput(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 16) : "";
}
