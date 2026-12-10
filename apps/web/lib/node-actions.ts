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

/**
 * The state to show for one machine. The agent that reports machine states stops with the lab, so
 * after a whole-lab Stop or Pause the last heartbeat is stale; the lab's own status wins then.
 */
export function effectiveNodeState(state: string, labStatus: string | undefined): string {
  if (labStatus === "stopped") return "stopped";
  if (labStatus === "paused" && (state === "running" || state === "starting")) return "paused";
  return state;
}

const WORDS: Record<string, string> = {
  exited: "Stopped",
  created: "Stopped",
  dead: "Stopped",
  poweroff: "Stopped",
  paused: "Paused",
  suspended: "Suspended",
  saved: "Saved",
};

/** Plain word for a machine state ("exited" -> "Stopped"). */
export function stateWord(state: string): string {
  return WORDS[state] ?? state.charAt(0).toUpperCase() + state.slice(1);
}
