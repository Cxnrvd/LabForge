import type { NextConfig } from "next";

const apiBase = process.env.LABFORGE_API_URL ?? "http://127.0.0.1:8000";

// The dev server cannot forward WebSockets, so the browser talks to the API directly for them.
const wsOrigin = apiBase.replace(/^http/, "ws");

const config: NextConfig = {
  reactStrictMode: true,
  transpilePackages: ["@labforge/schema"],
  env: process.env.NODE_ENV === "development" ? { NEXT_PUBLIC_LABFORGE_WS_ORIGIN: wsOrigin } : {},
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
