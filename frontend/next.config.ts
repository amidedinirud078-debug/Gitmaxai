import type { NextConfig } from "next";

// The current frontend uses only static App Router output. Keep API calls
// pointed at the separately hosted FastAPI service through a build-time env var.
const nextConfig: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  output: "export",
};

export default nextConfig;
