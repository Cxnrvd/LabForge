/** Stamp copies: names, positions and counts for many copies of one machine. */

export type StampLayout = "row" | "grid" | "around";

export const MAX_STAMP = 50;

/** `ws{nn}` -> ws01, `ws{n}` -> ws1. A pattern with no number marker gets two digits added. */
export function stampName(pattern: string, n: number): string {
  const p = /\{nn?\}/.test(pattern) ? pattern : `${pattern}{nn}`;
  return p.replace("{nn}", String(n).padStart(2, "0")).replace("{n}", String(n));
}

/** Default pattern from a hostname: `ws01` -> `ws{nn}`, `kali` -> `kali{nn}`. */
export function defaultPattern(hostname: string): string {
  return `${hostname.replace(/\d+$/, "")}{nn}`;
}

const HOST_RE = /^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/;

/** The next `count` names from the pattern that are valid and not in `taken` (compared without case). */
export function stampNames(pattern: string, count: number, taken: Iterable<string>): { names: string[]; error: string | null } {
  if (!Number.isInteger(count) || count < 1 || count > MAX_STAMP) return { names: [], error: `Count must be 1 to ${MAX_STAMP}.` };
  const used = new Set([...taken].map((t) => t.toLowerCase()));
  const names: string[] = [];
  for (let n = 1; names.length < count && n < 10_000; n++) {
    const name = stampName(pattern, n);
    if (!HOST_RE.test(name)) return { names: [], error: "That pattern makes names that are not valid host names." };
    if (!used.has(name.toLowerCase())) names.push(name);
  }
  return { names, error: names.length < count ? "Could not find enough free names." : null };
}

/** Where copy `i` of `count` goes, relative to the original at (x, y). */
export function stampPosition(layout: StampLayout, i: number, count: number, x: number, y: number): { x: number; y: number } {
  const dx = 220, dy = 140;
  if (layout === "row") return { x: x + dx * (i + 1), y };
  if (layout === "grid") {
    const cols = Math.ceil(Math.sqrt(count + 1));
    const k = i + 1;
    return { x: x + dx * (k % cols), y: y + dy * Math.floor(k / cols) };
  }
  const r = 260 + Math.floor(count / 12) * 80;
  const a = (2 * Math.PI * i) / count;
  return { x: Math.round(x + r * Math.cos(a)), y: Math.round(y + r * Math.sin(a)) };
}

/** Where the layout starts for copies placed in a zone: the original's spot is replaced by the zone's top left (or centre for "around"). */
export function stampOrigin(layout: StampLayout, zone: { x: number; y: number; width: number; height: number }): { x: number; y: number } {
  if (layout === "around") return { x: Math.round(zone.x + zone.width / 2 - 90), y: Math.round(zone.y + zone.height / 2 - 40) };
  return { x: zone.x + 16 - 220, y: zone.y + 40 };
}
