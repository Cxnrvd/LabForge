import { getStoredToken } from "./client";

/**
 * Where the browser opens lab WebSockets.
 *
 * The Next.js dev server rewrites HTTP calls to the API but cannot forward WebSockets, so in
 * development next.config sets NEXT_PUBLIC_LABFORGE_WS_ORIGIN to the API's own address.
 * When it is not set (a build served behind one hostname), the page's own host is used.
 */
export function labWsUrl(labId: number): string | null {
  if (typeof window === "undefined") return null;
  const direct = process.env.NEXT_PUBLIC_LABFORGE_WS_ORIGIN;
  const base = direct
    ? direct.replace(/\/$/, "")
    : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;
  return `${base}/api/v1/labs/${labId}/ws`;
}

/**
 * The Sec-WebSocket-Protocol list used to send the stored bearer token
 * (if any) through the WebSocket handshake. The server reads the entry
 * that starts with ``labforge.token.`` and compares it against the
 * configured agent token. Returns ``undefined`` when no token is stored
 * so the socket opens without a subprotocol header.
 */
export function wsAuthProtocols(): string[] | undefined {
  const token = getStoredToken();
  if (!token) return undefined;
  return ["labforge.v1", `labforge.token.${token}`];
}
