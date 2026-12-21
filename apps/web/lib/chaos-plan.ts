/** Helpers for the chaos plan timeline. */

export interface TimelineStep {
  id: string;
  at: number;
  host: string;
  seconds: number;
}

/** "T+05:00" for 300 seconds. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const mm = String(m).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h > 0 ? `T+${h}:${mm}:${ss}` : `T+${mm}:${ss}`;
}

/** Read "5", "5:30" or "1:05:00" as seconds, or null when it is not a time. Plain numbers are minutes. */
export function parseOffset(text: string): number | null {
  const t = text.trim();
  if (!/^\d+(:\d{1,2}){0,2}$/.test(t)) return null;
  const parts = t.split(":").map(Number);
  if (parts.length === 1) return parts[0]! * 60;
  if (parts.length === 2) return parts[0]! * 60 + parts[1]!;
  return parts[0]! * 3600 + parts[1]! * 60 + parts[2]!;
}

/** Axis ticks and the length the lanes cover: at least 5 minutes, rounded up to a whole tick. */
export function axis(steps: TimelineStep[]): { length: number; ticks: number[] } {
  const end = Math.max(300, ...steps.map((s) => s.at + s.seconds));
  const tick = end <= 1800 ? 300 : end <= 7200 ? 900 : 3600;
  const length = Math.ceil(end / tick) * tick;
  const ticks: number[] = [];
  for (let t = 0; t <= length; t += tick) ticks.push(t);
  return { length, ticks };
}

/** Left offset and width of a bar, as percentages of the axis. */
export function bar(step: TimelineStep, length: number): { left: number; width: number } {
  return { left: (step.at / length) * 100, width: Math.max(8, (step.seconds / length) * 100) };
}

/** Machines that have steps, in the order they first appear. */
export function lanes(steps: TimelineStep[]): string[] {
  return [...new Set(steps.map((s) => s.host))];
}
