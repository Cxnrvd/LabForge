import { describe, expect, it } from "vitest";

import { allowedHosts, hostName, mayInjectToken } from "./middleware";

/**
 * B1: the API token must not be injected for callers that could be a lab
 * container or a hostile cross-origin page riding the proxy. The network
 * bind (127.0.0.1) is the primary boundary; these cover the header-level
 * guards the middleware still applies.
 */
describe("middleware host handling", () => {
  it("strips the port from a host header", () => {
    expect(hostName("localhost:3000")).toBe("localhost");
    expect(hostName("127.0.0.1:3000")).toBe("127.0.0.1");
    expect(hostName("[::1]:3000")).toBe("[::1]");
  });

  it("allows only loopback names by default", () => {
    const hosts = allowedHosts();
    expect(hosts).toContain("127.0.0.1");
    expect(hosts).toContain("localhost");
    expect(hosts).not.toContain("evil.example.com");
    expect(hosts).not.toContain("host.docker.internal");
  });
});

describe("token injection guard (mayInjectToken)", () => {
  it("refuses a cross-origin browser fetch (DNS-rebinding vector)", () => {
    expect(mayInjectToken("cross-site")).toBe(false);
    expect(mayInjectToken("same-site")).toBe(false);
  });

  it("allows the app's own same-origin calls and non-browser callers", () => {
    expect(mayInjectToken("same-origin")).toBe(true);
    expect(mayInjectToken("none")).toBe(true);
    expect(mayInjectToken(null)).toBe(true);
  });
});
