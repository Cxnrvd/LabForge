/** Pasting machines: which names and addresses clash with the lab, and what they become. */

export interface Pasted {
  /** Id of the copied machine, so its links can follow it. */
  sourceId: string;
  hostname: string;
  ip: string;
}

export interface Clash {
  kind: "hostname" | "ip";
  from: string;
  to: string;
}

export interface PastePlan {
  items: Pasted[];
  clashes: Clash[];
}

/** `ws01` -> `ws02`, `kali` -> `kali2`. Keeps the width of the number, so ws09 -> ws10. */
export function nextName(hostname: string, taken: ReadonlySet<string>): string {
  const m = /^(.*?)(\d+)$/.exec(hostname);
  const stem = m ? m[1]! : hostname;
  const width = m ? m[2]!.length : 0;
  let n = m ? Number(m[2]) + 1 : 2;
  for (let guard = 0; guard < 10_000; guard++, n++) {
    const name = `${stem}${String(n).padStart(width, "0")}`;
    if (!taken.has(name.toLowerCase())) return name;
  }
  return `${hostname}-copy`;
}

/**
 * Work out what each pasted machine is called. A name or address that is free is kept; one that is
 * taken (by the lab or by an earlier pasted machine) is replaced by the next free one.
 */
export function planPaste(
  copied: { id: string; hostname: string; ip: string }[],
  existing: { hostname: string; ip: string }[],
  freeIp: (used: Set<string>) => string,
): PastePlan {
  const hosts = new Set(existing.map((e) => e.hostname.toLowerCase()));
  const ips = new Set(existing.map((e) => e.ip));
  const items: Pasted[] = [];
  const clashes: Clash[] = [];
  for (const c of copied) {
    let hostname = c.hostname;
    let ip = c.ip;
    if (hosts.has(hostname.toLowerCase())) {
      hostname = nextName(hostname, hosts);
      clashes.push({ kind: "hostname", from: c.hostname, to: hostname });
    }
    if (ips.has(ip)) {
      ip = freeIp(ips);
      clashes.push({ kind: "ip", from: c.ip, to: ip });
    }
    hosts.add(hostname.toLowerCase());
    ips.add(ip);
    items.push({ sourceId: c.id, hostname, ip });
  }
  return { items, clashes };
}

/** "3 IPs and 1 hostname clash", or null when nothing clashes. */
export function clashTitle(clashes: Clash[]): string | null {
  const ip = clashes.filter((c) => c.kind === "ip").length;
  const host = clashes.filter((c) => c.kind === "hostname").length;
  if (ip + host === 0) return null;
  const parts = [ip ? `${ip} ${ip === 1 ? "IP" : "IPs"}` : "", host ? `${host} ${host === 1 ? "hostname" : "hostnames"}` : ""].filter(Boolean);
  return `${parts.join(" and ")} ${ip + host === 1 ? "clashes" : "clash"}`;
}

const HOST_RE = /^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/;
const IP_RE = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/;

/** Problems with hand-edited names and addresses, keyed by row index. Empty when all are fine. */
export function reviewProblems(
  items: Pasted[],
  existing: { hostname: string; ip: string }[],
): Record<number, string> {
  const out: Record<number, string> = {};
  const hosts = new Set(existing.map((e) => e.hostname.toLowerCase()));
  const ips = new Set(existing.map((e) => e.ip));
  items.forEach((it, i) => {
    const h = it.hostname.toLowerCase();
    if (!HOST_RE.test(it.hostname)) out[i] = "That is not a valid host name.";
    else if (hosts.has(h)) out[i] = `${it.hostname} is already in the lab.`;
    else if (!IP_RE.test(it.ip) || it.ip.split(".").some((p) => Number(p) > 255)) out[i] = "That is not a valid IP address.";
    else if (ips.has(it.ip)) out[i] = `${it.ip} is already in the lab.`;
    hosts.add(h);
    ips.add(it.ip);
  });
  return out;
}
