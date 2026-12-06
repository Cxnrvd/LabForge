/** IPv4 helpers for per-zone subnets. Pure functions, no state. */

export interface Cidr {
  base: number;
  prefix: number;
}

export function ipToInt(ip: string): number | null {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(ip);
  if (!m) return null;
  const parts = m.slice(1).map(Number);
  if (parts.some((p) => p > 255)) return null;
  return ((parts[0]! << 24) | (parts[1]! << 16) | (parts[2]! << 8) | parts[3]!) >>> 0;
}

export function intToIp(n: number): string {
  return [n >>> 24, (n >>> 16) & 255, (n >>> 8) & 255, n & 255].join(".");
}

export function parseCidr(cidr: string): Cidr | null {
  const m = /^([\d.]+)\/(\d{1,2})$/.exec(cidr);
  if (!m) return null;
  const ip = ipToInt(m[1]!);
  const prefix = Number(m[2]);
  if (ip === null || prefix > 32) return null;
  const mask = prefix === 0 ? 0 : (0xffffffff << (32 - prefix)) >>> 0;
  return { base: (ip & mask) >>> 0, prefix };
}

export function formatCidr(c: Cidr): string {
  return `${intToIp(c.base)}/${c.prefix}`;
}

function size(c: Cidr): number {
  return 2 ** (32 - c.prefix);
}

export function cidrsOverlap(a: string, b: string): boolean {
  const x = parseCidr(a);
  const y = parseCidr(b);
  if (!x || !y) return false;
  return x.base < y.base + size(y) && y.base < x.base + size(x);
}

/** Next block of `subnetSize` inside `baseCidr` that overlaps none of `used`. Null when full. */
export function allocateSubnet(baseCidr: string, subnetSize: number, used: readonly string[]): string | null {
  const base = parseCidr(baseCidr);
  if (!base || subnetSize < base.prefix || subnetSize > 30) return null;
  const step = 2 ** (32 - subnetSize);
  for (let at = base.base; at < base.base + size(base); at += step) {
    const candidate = formatCidr({ base: at, prefix: subnetSize });
    if (!used.some((u) => cidrsOverlap(candidate, u))) return candidate;
  }
  return null;
}

/** First free host in `cidr`, starting at the `firstHost` offset when the subnet is large enough. */
export function nextHostIn(cidr: string, used: ReadonlySet<string>, firstHost = 10): string | null {
  const c = parseCidr(cidr);
  if (!c) return null;
  const last = c.base + size(c) - 2; // leave the broadcast address
  const start = c.base + (firstHost < size(c) - 2 ? firstHost : 1);
  for (let at = start; at <= last; at += 1) {
    const ip = intToIp(at);
    if (!used.has(ip)) return ip;
  }
  for (let at = c.base + 1; at < start; at += 1) {
    const ip = intToIp(at);
    if (!used.has(ip)) return ip;
  }
  return null;
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** The smallest box that contains the point, so a DMZ inside Corporate wins over Corporate. */
export function smallestContaining<T extends { box: Box }>(items: readonly T[], x: number, y: number): T | null {
  let best: T | null = null;
  for (const it of items) {
    const { box } = it;
    if (x < box.x || y < box.y || x > box.x + box.width || y > box.y + box.height) continue;
    if (!best || box.width * box.height < best.box.width * best.box.height) best = it;
  }
  return best;
}
