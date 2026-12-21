import type { LabPackRow, PackCheckResult, PackVerifyResults } from "@/lib/api/client";

export type CheckState = "passing" | "failing" | "never" | "running" | "blocked";

/** One line of the Checks tab: a check the pack defines, with its last result if any. */
export interface CheckRow {
  name: string;
  state: CheckState;
  result?: PackCheckResult;
}

/** "0.4 s", "12 s"; "n/a" when the result predates timings. */
export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "n/a";
  return ms < 10_000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 1000)} s`;
}

/** "14:01" in the viewer's time, or "n/a". */
export function clock(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "n/a" : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

/** "3 times, 1 s apart" for a failure that was retried. */
export function triesText(tries: number | null | undefined): string {
  if (!tries) return "n/a";
  return tries === 1 ? "Once" : `${tries} times, 1 s apart`;
}

/**
 * The checks of one pack on one machine: the names the pack will run, then any result with a
 * name the pack no longer lists. A check with no result yet is "never run".
 */
export function rowsFor(
  pack: Pick<LabPackRow, "pack_id" | "checks"> & { check_names?: string[] },
  verify: PackVerifyResults | null,
  host: string,
  opts: { running: boolean; blocked: boolean },
): CheckRow[] {
  const results = (verify?.hosts[host]?.checks ?? []).filter((c) => c.pack === pack.pack_id);
  const byName = new Map(results.map((r) => [r.check, r]));
  const names = [...(pack.check_names ?? []), ...results.map((r) => r.check).filter((n) => !(pack.check_names ?? []).includes(n))];
  return names.map((name) => {
    const result = byName.get(name);
    const state: CheckState = opts.running
      ? "running"
      : opts.blocked
        ? "blocked"
        : !result
          ? "never"
          : result.status === "ok"
            ? "passing"
            : "failing";
    return { name, result, state };
  });
}

/** Passing and total over a set of rows. */
export function tally(rows: readonly CheckRow[]): { passing: number; total: number } {
  return { passing: rows.filter((r) => r.state === "passing").length, total: rows.length };
}

/** The word on the badge beside the summary. */
export function health(opts: { running: boolean; ran: boolean; failing: number }): "checking" | "never" | "healthy" | "partial" {
  if (opts.running) return "checking";
  if (!opts.ran) return "never";
  return opts.failing > 0 ? "partial" : "healthy";
}
