import type { ValidationIssue } from "@labforge/schema";

/** Errors first, then warnings, keeping the order the checks found them in. */
export function orderIssues(issues: readonly ValidationIssue[]): ValidationIssue[] {
  return [...issues.filter((i) => i.severity === "error"), ...issues.filter((i) => i.severity !== "error")];
}

/** "5 VMs", "1 container": what the machines run as on this provider. */
export function machinesHint(provider: string, count: number): string {
  if (count === 0) return "None yet";
  const noun = provider === "docker" ? "container" : "VM";
  return `${count} ${noun}${count === 1 ? "" : "s"}`;
}

/** The sentence under the Validation list's title, from how many of each there are. */
export function issueSummary(errors: number, warnings: number): string {
  const e = `${errors} ${errors === 1 ? "error" : "errors"}`;
  const w = `${warnings} ${warnings === 1 ? "warning" : "warnings"}`;
  return `${e}, ${w}`;
}

/** Gigabytes with one decimal below 10, none above: "13 GB", "4.5 GB". */
export function gb(mb: number): string {
  const v = mb / 1024;
  return `${v >= 10 ? Math.round(v) : Math.round(v * 10) / 10} GB`;
}
