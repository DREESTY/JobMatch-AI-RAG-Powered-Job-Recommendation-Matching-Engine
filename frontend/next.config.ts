import type { NextConfig } from "next";

if (process.env.VERCEL && !process.env.BACKEND_URL) {
  throw new Error("Set the environment variable BACKEND_URL to the address of the API.");
}

// Read at build time. The browser only talks to this origin, which keeps the session
// cookie first-party even when the API is hosted on another domain.
const backendUrl = (process.env.BACKEND_URL ?? "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  // The Dockerfile asks for a self-contained server; `npm start` and Vercel do not need one.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  outputFileTracingRoot: __dirname,
  poweredByHeader: false,
  experimental: {
    // AI explanations and large CSV imports can take longer than the default 30 s.
    proxyTimeout: 180_000,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        ],
      },
    ];
  },
};

export default nextConfig;
