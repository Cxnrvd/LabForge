import { TACTICS, type Tactic } from "@/lib/attack";
import type { PackFidelity, PackSummary } from "@/lib/api/client";
import type { Fidelity } from "@/components/ui/status-badge";

/** The API names two weaker fidelities; the design groups them as "Evidence only". */
export function toFidelity(f: PackFidelity): Fidelity {
  return f === "real" ? "real" : f === "equivalent" ? "equivalent" : "evidence";
}

export type PlatformKey = "docker" | "linux" | "windows";

export function platformsOf(p: PackSummary): PlatformKey[] {
  const out: PlatformKey[] = [];
  if (p.platforms.docker) out.push("docker");
  if (p.platforms.linux) out.push("linux");
  if (p.platforms.windows) out.push("windows");
  return out;
}

export interface PackFilters {
  query: string;
  kind: string;
  platform: PlatformKey | "any";
  fidelity: Fidelity | "any";
  tactic: string;
  hasChecks: boolean;
}

export const NO_FILTERS: PackFilters = { query: "", kind: "all", platform: "any", fidelity: "any", tactic: "any", hasChecks: false };

export function isFiltered(f: PackFilters): boolean {
  return (
    f.query.trim() !== "" || f.kind !== "all" || f.platform !== "any" || f.fidelity !== "any" || f.tactic !== "any" || f.hasChecks
  );
}

/** Tactic definitions for a pack's ATT&CK tags, in kill-chain order. Unknown tactic names are dropped. */
export function tacticsOf(p: PackSummary): Tactic[] {
  const names = new Set(p.attack_tags.map((t) => t.tactic.toLowerCase().replace(/[-_ ]+/g, "")));
  return TACTICS.filter((t) => names.has(t.id) || names.has(t.label.toLowerCase().replace(/[-_ ]+/g, "")));
}

export function filterPacks(packs: readonly PackSummary[], f: PackFilters): PackSummary[] {
  const q = f.query.trim().toLowerCase();
  return packs.filter((p) => {
    if (f.kind !== "all" && p.kind !== f.kind) return false;
    if (f.platform !== "any" && !platformsOf(p).includes(f.platform)) return false;
    if (f.fidelity !== "any" && toFidelity(p.fidelity) !== f.fidelity) return false;
    if (f.tactic !== "any" && !tacticsOf(p).some((t) => t.id === f.tactic)) return false;
    if (f.hasChecks && p.checks === 0) return false;
    if (!q) return true;
    return (
      p.id.includes(q) ||
      p.title.toLowerCase().includes(q) ||
      p.cves.some((c) => c.toLowerCase().includes(q)) ||
      p.tags.some((t) => t.toLowerCase().includes(q))
    );
  });
}

/** "17 packs · 9 real · 5 equivalent · 3 evidence only" */
export function summaryLine(packs: readonly PackSummary[]): string {
  const n = (f: Fidelity): number => packs.filter((p) => toFidelity(p.fidelity) === f).length;
  const parts = [`${packs.length} pack${packs.length === 1 ? "" : "s"}`];
  if (n("real")) parts.push(`${n("real")} real`);
  if (n("equivalent")) parts.push(`${n("equivalent")} equivalent`);
  if (n("evidence")) parts.push(`${n("evidence")} evidence only`);
  return parts.join(" · ");
}

export type CheckKind = "tcp" | "http" | "command" | "file" | "service";

export interface DescribedCheck {
  kind: CheckKind;
  name: string;
  /** What it tests, in a short line: "http GET /cgi-bin/x matches root:". */
  target: string;
}

/** One verify check from the API, reduced to a type, a name and a one-line target. */
export function describeCheck(c: Record<string, unknown>, pack?: Pick<PackSummary, "fixed" | "params">): DescribedCheck {
  const raw = (k: string): string => (typeof c[k] === "string" ? (c[k] as string) : "");
  const s = (k: string): string => (pack ? fillParams(raw(k), pack) : raw(k));
  const kind = (s("type") || "command") as CheckKind;
  let target = "";
  if (kind === "http") {
    const expect = s("expect_body_regex") ? ` matches ${s("expect_body_regex")}` : c["expect_status"] ? ` returns ${String(c["expect_status"])}` : "";
    target = `http GET ${s("url")}${expect}`;
  } else if (kind === "tcp") target = `tcp port ${String(c["port"] ?? "")} answers`;
  else if (kind === "file") target = `file ${s("path")}${s("expect_regex") ? ` matches ${s("expect_regex")}` : " exists"}`;
  else if (kind === "service") target = `service ${s("service")} is running`;
  else target = `command ${s("command")}`;
  return { kind, name: s("name") || target, target };
}

/** Fills `{{ params.x }}` in a check's text with the pack's fixed or default value; unknown names stay readable as <x>. */
export function fillParams(text: string, pack: Pick<PackSummary, "fixed" | "params">): string {
  return text.replace(/\{\{\s*params\.(\w+)\s*\}\}/g, (_m, name: string) => {
    const fixed = pack.fixed[name];
    if (fixed !== undefined && fixed !== null) return String(fixed);
    const def = pack.params[name]?.default;
    return def !== undefined && def !== null ? String(def) : `<${name}>`;
  });
}
