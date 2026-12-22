/** Turning imported machines into canvas machines: keep names and addresses when free, renumber when not. */

export interface ImportedMachine {
  host: string;
  ip: string | null;
  type: string;
  os: string | null;
  roles: string[];
  needs_choice: boolean;
  open_ports?: number[];
  suggested_pack?: string | null;
  /** Packs that rebuild what the scan saw, ready to attach to the machine. */
  packs?: Array<{ id: string; params: Record<string, unknown> }>;
  scan_status?: "reproducible" | "approximate" | "stub" | "unknown";
  services?: Array<{ port: number; service: string; status: string; pack_id: string | null; note: string }>;
  /** Set in the dialog: attach the matched packs. Defaults to on. */
  attach_packs?: boolean;
}

export interface PlannedMachine extends ImportedMachine {
  finalHost: string;
  finalIp: string;
  hostRenamed: boolean;
  ipRenumbered: boolean;
}

function ipToInt(ip: string): number | null {
  const p = ip.split(".").map(Number);
  return p.length === 4 && p.every((n) => Number.isInteger(n) && n >= 0 && n <= 255) ? ((p[0]! << 24) >>> 0) + (p[1]! << 16) + (p[2]! << 8) + p[3]! : null;
}

export function inCidr(ip: string, cidr: string): boolean {
  const [base, bits] = cidr.split("/");
  const a = ipToInt(ip), b = ipToInt(base ?? ""), n = Number(bits);
  if (a == null || b == null || !Number.isInteger(n)) return false;
  const mask = n === 0 ? 0 : (~0 << (32 - n)) >>> 0;
  return ((a & mask) >>> 0) === ((b & mask) >>> 0);
}

/** A valid host name from whatever the file called the machine. */
export function cleanHost(name: string): string {
  const s = name.replace(/[^A-Za-z0-9-]/g, "-").replace(/^-+|-+$/g, "").slice(0, 63);
  return s || "machine";
}

export function planImport(
  rows: ImportedMachine[],
  usedHosts: Iterable<string>,
  usedIps: Iterable<string>,
  cidr: string,
  allocIp: (used: Set<string>) => string,
): { machines: PlannedMachine[]; renamed: number; renumbered: number } {
  const hosts = new Set([...usedHosts].map((h) => h.toLowerCase()));
  const ips = new Set(usedIps);
  let renamed = 0, renumbered = 0;
  const machines = rows.map((r) => {
    let finalHost = cleanHost(r.host);
    let hostRenamed = false;
    for (let i = 2; hosts.has(finalHost.toLowerCase()); i++) {
      finalHost = `${cleanHost(r.host).replace(/\d+$/, "")}${i}`;
      hostRenamed = true;
    }
    hosts.add(finalHost.toLowerCase());
    let finalIp = r.ip ?? "";
    let ipRenumbered = false;
    if (!finalIp || !inCidr(finalIp, cidr) || ips.has(finalIp)) {
      ipRenumbered = !!r.ip;
      finalIp = allocIp(ips);
    }
    ips.add(finalIp);
    if (hostRenamed) renamed++;
    if (ipRenumbered) renumbered++;
    return { ...r, finalHost, finalIp, hostRenamed, ipRenumbered };
  });
  return { machines, renamed, renumbered };
}

/** "Pasted 4 machines. 3 IPs and 1 hostname were re-numbered." */
export function clashSummary(total: number, renamed: number, renumbered: number): string {
  const bits = [renumbered ? `${renumbered} ${renumbered === 1 ? "IP" : "IPs"}` : "", renamed ? `${renamed} ${renamed === 1 ? "hostname" : "hostnames"}` : ""].filter(Boolean);
  const base = `Added ${total} ${total === 1 ? "machine" : "machines"}.`;
  return bits.length ? `${base} ${bits.join(" and ")} ${renumbered + renamed === 1 ? "was" : "were"} re-numbered.` : base;
}
