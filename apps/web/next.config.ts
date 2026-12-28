import type { NextConfig } from "next";

const apiBase = process.env.LABFORGE_API_URL ?? "http://127.0.0.1:8000";

// The dev server cannot forward WebSockets, so the browser talks to the API directly for them.
const wsOrigin = apiBase.replace(/^http/, "ws");

const config: NextConfig = {
  reactStrictMode: true,
  transpilePackages: ["@labforge/schema"],
  env: process.env.NODE_ENV === "development" ? { NEXT_PUBLIC_LABFORGE_WS_ORIGIN: wsOrigin } : {},
  // Without this, Next.js answers 500 after 30 seconds. Stopping or destroying a lab of virtual
  // machines takes minutes, so the window showed an error while the lab was still being removed.
  experimental: { proxyTimeout: 60 * 60 * 1000 },
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${apiBase}/api/v1/:path*`,
      },
    ];
  },
};

export default config;
