import type { NextConfig } from "next";

// Fixed when the page is built. `next/link` and the router add it by themselves; images, requests to the API and
// full page loads use lib/base-path.ts.
const basePath = process.env.DURISENSE_BASE_PATH ?? "";

const nextConfig: NextConfig = {
  basePath,
  env: { NEXT_PUBLIC_BASE_PATH: basePath },
  distDir: process.env.DURISENSE_NEXT_DIST_DIR ?? ".next",
  allowedDevOrigins: ["127.0.0.1", "localhost"],
  output: "standalone",
  // Libraries are updated on purpose, after the checks of .github/workflows/checks.yml.
  experimental: { agentUpgrade: false },
  images: {
    formats: ["image/avif", "image/webp"],
  },
  async rewrites() {
    const apiOrigin = process.env.DURISENSE_API_ORIGIN ?? "http://127.0.0.1:8000";
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default nextConfig;
