import { NextResponse, type NextRequest } from "next/server";

/**
 * Runs in front of the /api/v1 proxy.
 *
 * 1. Host check. A hostile page can point its own domain at 127.0.0.1 ("DNS rebinding") and
 *    then talk to this server as if it were same-origin. Only names we expect get through.
 * 2. Token injection. When LABFORGE_AGENT_TOKEN is set (the Docker setup sets it) the server adds
 *    the bearer header itself, so the secret never reaches the browser and nobody has to paste it
 *    into Settings. Requests that already carry an Authorization header are left alone.
 *
 * Security note (B1): the token is a shared secret. Injecting it for any
 * reachable caller means anything that can open a socket to this server gets
 * full API access. The network boundary is the real protection: `next start`
 * and the desktop launcher both bind 127.0.0.1, so a lab container (which
 * reaches the host only through a gateway IP, never loopback) cannot connect.
 * On top of that, we refuse to inject the token for a cross-site or
 * cross-subdomain browser request (Sec-Fetch-Site cross-site/same-site), so a
 * hostile page in the user's own browser cannot have the token attached to a
 * cross-origin call it makes. This is NOT what stops DNS rebinding: a rebound
 * page talks to itself, so the browser marks that fetch same-origin and
 * Sec-Fetch-Site would allow it. Rebinding is stopped by the Host check above,
 * because the rebound request still carries the attacker's domain in the Host
 * header and that name is not in the allow-list. A per-launch token scoped to
 * the app's own window (Electron Phase D) is the remaining hardening for the
 * shared-machine, other-local-process case.
 */
const DEFAULT_HOSTS = ["127.0.0.1", "localhost", "[::1]", "::1"];

export function allowedHosts(): string[] {
  const extra = (process.env.LABFORGE_ALLOWED_HOSTS ?? "")
    .split(",")
    .map((h) => h.trim().toLowerCase())
    .filter(Boolean);
  return [...DEFAULT_HOSTS, ...extra];
}

/** Host header -> bare name (strips port, keeps a bracketed IPv6 literal). */
export function hostName(host: string): string {
  const h = host.toLowerCase();
  return h.startsWith("[") ? h.slice(0, h.indexOf("]") + 1) : (h.split(":")[0] ?? "");
}

/**
 * Whether the token may be injected for this request. A cross-site or
 * cross-subdomain browser fetch sets Sec-Fetch-Site to cross-site/same-site;
 * the app's own same-origin calls send same-origin/none, and non-browser
 * callers omit the header. We inject for the latter two and refuse the former,
 * so a hostile page cannot get the token attached to a cross-origin request.
 * (DNS rebinding looks same-origin to the browser, so it is caught by the Host
 * check, not here.)
 */
export function mayInjectToken(secFetchSite: string | null): boolean {
  if (secFetchSite === "cross-site" || secFetchSite === "same-site") return false;
  return true;
}

export function middleware(req: NextRequest): NextResponse {
  const host = req.headers.get("host") ?? "";
  const name = hostName(host);
  if (name && !allowedHosts().includes(name)) {
    return NextResponse.json({ detail: { detail: `Host ${host} is not allowed`, code: "host_not_allowed" } }, { status: 400 });
  }

  const token = process.env.LABFORGE_AGENT_TOKEN;
  if (!token || req.headers.get("authorization")) return NextResponse.next();
  if (!mayInjectToken(req.headers.get("sec-fetch-site"))) return NextResponse.next();
  const headers = new Headers(req.headers);
  headers.set("authorization", `Bearer ${token}`);
  return NextResponse.next({ request: { headers } });
}

export const config = { matcher: "/api/v1/:path*" };
