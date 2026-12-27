/**
 * How long until a page asks again, or `false` to stop.
 *
 * Only a deleted lab ends the asking. Any other error (a busy API, a dropped connection) can pass, and
 * a page that stopped there kept showing "building" for a lab that had long been running.
 */
export function pollUnlessGone(error: unknown, everyMs: number): number | false {
  const code = (error as { code?: unknown } | null | undefined)?.code;
  return code === "not_found" || code === "no_workspace" ? false : everyMs;
}
