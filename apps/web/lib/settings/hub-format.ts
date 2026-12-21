/** Small helpers for the settings sub-pages. */

export function fmtSize(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(bytes >= 10 * 1024 ** 3 ? 0 : 1)} GB`;
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(bytes >= 10 * 1024 ** 2 ? 0 : 1)} MB`;
  if (bytes <= 0) return "0 GB";
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** "Today", "Yesterday", "41 days ago", or "Not recorded". */
export function daysAgo(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "Not recorded";
  const days = Math.floor((now.getTime() - new Date(iso).getTime()) / 86_400_000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  return `${days} days ago`;
}

/** Whether a box or image counts as unused: no lab uses it and it was last used over `days` days ago. */
export function unusedFor(iso: string | null, inUseBy: string[], days: number, now: Date = new Date()): boolean {
  if (inUseBy.length) return false;
  if (!iso) return true;
  return (now.getTime() - new Date(iso).getTime()) / 86_400_000 >= days;
}

/** "64 GB", "64" or "" to a number. Empty is no limit (null). Bad text is undefined. */
export function parseQuota(text: string): number | null | undefined {
  const t = text.trim().replace(/\s*gb$/i, "");
  if (t === "") return null;
  if (!/^\d+$/.test(t)) return undefined;
  return Number.parseInt(t, 10);
}

export function quotaText(value: number | null, unit = ""): string {
  return value === null ? "" : unit ? `${value} ${unit}` : String(value);
}

/** "Today 14:01", "1 Dec", or "Never". */
export function shortWhen(iso: string | null, now: Date = new Date()): string {
  if (!iso) return "Never";
  const d = new Date(iso);
  const hm = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  if (d.toDateString() === now.toDateString()) return `Today ${hm}`;
  const y = new Date(now.getTime() - 86_400_000);
  if (d.toDateString() === y.toDateString()) return `Yesterday ${hm}`;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(d.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
}

/** "2 min ago", "1 h ago", "3 days ago". */
export function ago(iso: string, now: Date = new Date()): string {
  const s = Math.max(0, Math.round((now.getTime() - new Date(iso).getTime()) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} days ago`;
}
