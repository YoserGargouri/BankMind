import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // image Docker légère : server.js autonome + dépendances minimales
  output: "standalone",
  poweredByHeader: false,
  reactStrictMode: true,
};

export default nextConfig;
