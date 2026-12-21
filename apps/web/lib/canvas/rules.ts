import type { FirewallMachine, FirewallRuleGroup } from "@/lib/api/client";

function groups(items: FirewallRuleGroup[]): string {
  return items.map((g) => `${g.what} from ${g.from.join(", ")}`).join(" · ");
}

/** The card's sentence for one machine, as in "Accepts: tcp/80 from kali. Everything else from the lab: blocked." */
export function ruleSentence(m: FirewallMachine): string {
  if (m.state === "open") return "Open. Attacker machines stay open so callbacks land.";
  if (m.state === "off") return "Not enforced.";
  const parts: string[] = [];
  if (m.accepts.length) parts.push(`Accepts: ${groups(m.accepts)}.`);
  if (m.blocks.length) parts.push(`Blocks: ${groups(m.blocks)}.`);
  parts.push(m.nothing_allowed ? "Nothing is allowed in from the lab." : "Everything else from the lab: blocked.");
  return parts.join(" ");
}
