/** Helpers for the tabletop editor and run view. */

import type { Tabletop, TabletopDraft } from "@/lib/api/client";
import { parseOffset } from "@/lib/chaos-plan";

export interface EditRow {
  id?: string;
  title: string;
  body: string;
  /** Minutes as typed: "5", or mm:ss. */
  at: string;
}

/** Seconds as the minutes text the editor shows: 300 gives "5", 330 gives "5:30". */
export function minutesText(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return s === 0 ? String(m) : `${m}:${String(s).padStart(2, "0")}`;
}

/** Why the draft cannot be saved yet, or null. */
export function draftProblem(title: string, rows: EditRow[]): string | null {
  if (!title.trim()) return "Give the exercise a title.";
  if (rows.length === 0) return "Add at least one message.";
  for (const [i, r] of rows.entries()) {
    if (!r.title.trim()) return `Message ${i + 1} needs a title.`;
    if (parseOffset(r.at) === null) return `Message ${i + 1}: use minutes such as 5, or mm:ss such as 5:30.`;
  }
  return null;
}

export function toDraft(title: string, description: string, prompts: string, rows: EditRow[]): TabletopDraft {
  return {
    title: title.trim(),
    description: description.trim(),
    prompts: prompts.split("\n").map((p) => p.trim()).filter(Boolean),
    messages: rows.map((r) => ({ ...(r.id ? { id: r.id } : {}), title: r.title.trim(), body: r.body.trim(), at: parseOffset(r.at) ?? 0 })),
  };
}

/** The message on screen (last one sent), the ones still to send in queue order, and how many were sent. */
export function runView(t: Tabletop): { current: (Tabletop["messages"][number] & { sentAt: number }) | null; queue: Tabletop["messages"]; sent: number } {
  const sent = t.run?.sent ?? [];
  const byId = new Map(t.messages.map((m) => [m.id, m] as const));
  const last = sent[sent.length - 1];
  const m = last ? byId.get(last.message) : undefined;
  const sentIds = new Set(sent.map((s) => s.message));
  return { current: m && last ? { ...m, sentAt: last.at } : null, queue: t.messages.filter((x) => !sentIds.has(x.id)), sent: sent.length };
}

/** Move one message up or down in the queue. Returns the new order of ids. */
export function moveId(order: string[], id: string, by: -1 | 1): string[] {
  const i = order.indexOf(id);
  const j = i + by;
  if (i < 0 || j < 0 || j >= order.length) return order;
  const next = [...order];
  [next[i], next[j]] = [next[j]!, next[i]!];
  return next;
}

/** "14:05" in UTC, for decision and message times. */
export function utcClock(seconds: number): string {
  const d = new Date(seconds * 1000);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}
