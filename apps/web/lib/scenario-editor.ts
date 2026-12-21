/** Pure helpers for the scenario editor: times, new steps, and the fields each kind of step needs. */

export interface DraftStep {
  at: string;
  name: string;
  host?: string | null;
  do: string;
  with: Record<string, string>;
  expect_regex?: string | null;
  continue_on_error?: boolean;
  timeout?: number;
  technique?: string | null;
}

export interface DraftQuestion {
  id: string;
  text: string;
  answer: string;
  accept?: string[];
  points: number;
  hint?: string;
}

export interface DraftSlot {
  description?: string;
  types?: string[];
  pack?: string | null;
  role?: string | null;
  os_family?: string | null;
}

export interface DraftScenario {
  id: string;
  title: string;
  description?: string;
  difficulty: string;
  tags?: string[];
  slots: Record<string, DraftSlot>;
  params?: Record<string, Record<string, unknown>>;
  steps: DraftStep[];
  questions: DraftQuestion[];
  briefing?: string;
  debrief?: string;
}

/** `+1m30s`, `+90`, `+1h` to seconds. Returns null when it is not a time. */
export function parseOffset(text: string): number | null {
  const m = /^\+?(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$/.exec(text.trim());
  if (!m || !(m[1] || m[2] || m[3])) return null;
  return Number(m[1] ?? 0) * 3600 + Number(m[2] ?? 0) * 60 + Number(m[3] ?? 0);
}

/** Seconds to the file format: 0 -> `+0s`, 90 -> `+1m30s`. */
export function formatOffset(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
  return `+${h ? `${h}h` : ""}${m ? `${m}m` : ""}${r || (!h && !m) ? `${r}s` : ""}`;
}

/** Seconds as the ruler and the time field show them: T+01:30. */
export function clock(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** mm:ss (or just seconds) typed in the time field, as seconds. */
export function parseClock(text: string): number | null {
  const m = /^(?:(\d+):)?(\d{1,2})$/.exec(text.trim());
  if (!m) return null;
  return Number(m[1] ?? 0) * 60 + Number(m[2]);
}

export const FIELDS: Record<string, Array<{ key: string; label: string; multiline?: boolean }>> = {
  exec: [{ key: "command", label: "Command", multiline: true }],
  http: [{ key: "url", label: "Address" }],
  write_file: [{ key: "path", label: "Path" }, { key: "content", label: "Content", multiline: true }],
  decoy: [{ key: "path", label: "Path" }, { key: "content", label: "Content", multiline: true }],
  send_mail: [{ key: "server", label: "Mail machine (slot)" }, { key: "to", label: "To" }, { key: "subject", label: "Subject" }],
  inject: [{ key: "text", label: "Message", multiline: true }],
  verify: [],
  wait_for: [{ key: "command", label: "Command", multiline: true }],
};

export const ACTION_LABEL: Record<string, string> = {
  exec: "Run a command", http: "HTTP request", write_file: "Plant a file", decoy: "Decoy", send_mail: "Send an email",
  inject: "Message to teams", verify: "Check packs", wait_for: "Wait for",
};

/** A step with every field its kind needs, set to a harmless starting value. */
export function newStep(kind: string, at: number, host: string | null): DraftStep {
  const needs = FIELDS[kind] ?? [];
  const w: Record<string, string> = {};
  for (const f of needs) w[f.key] = f.key === "server" ? (host ?? "") : f.key === "path" ? "/tmp/example.txt" : f.key === "url" ? "http://" : f.key === "to" ? "user@example.test" : f.key === "subject" ? "Subject" : f.key === "text" ? "Message for the teams" : f.key === "command" ? "true" : "text";
  return { at: formatOffset(at), name: ACTION_LABEL[kind] ?? kind, host: kind === "inject" ? null : host, do: kind, with: w, timeout: 60 };
}

export function sortSteps(steps: DraftStep[]): DraftStep[] {
  return [...steps].sort((a, b) => (parseOffset(a.at) ?? 0) - (parseOffset(b.at) ?? 0));
}

export function blankScenario(): DraftScenario {
  return {
    id: "my-scenario", title: "My scenario", difficulty: "intro",
    slots: { attacker: { types: ["attacker"] }, victim: { os_family: "linux" } },
    steps: [newStep("exec", 0, "attacker")], questions: [],
  };
}

/** Where a step sits on the ruler, as a percentage of its length. */
export function position(at: string, total: number): number {
  return Math.min(100, ((parseOffset(at) ?? 0) / Math.max(total, 1)) * 100);
}

/** Ruler length: the last step plus a minute, never under five minutes. */
export function rulerLength(steps: DraftStep[]): number {
  return Math.max(300, ...steps.map((s) => parseOffset(s.at) ?? 0)) + 60;
}
