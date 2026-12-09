/** What one machine of a lab can be told to do, given the state the monitor last saw. */
export type NodeAction = "start" | "stop" | "pause" | "resume";

/** States where the machine is up (or on its way up), so it can be paused or stopped. */
const UP = new Set(["running", "starting", "unhealthy", "installing"]);
/** States where the machine is frozen or saved, so it can be resumed. */
const FROZEN = new Set(["paused", "suspended", "saved"]);

export function nodeActions(state: string): NodeAction[] {
  if (UP.has(state)) return ["pause", "stop"];
  if (FROZEN.has(state)) return ["resume", "stop"];
  return ["start"];
}
