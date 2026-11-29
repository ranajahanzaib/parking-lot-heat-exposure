import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  distDir: ".next-thermal",
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  webpack(config, { dev }) {
    if (dev) {
      config.watchOptions = {
        ...config.watchOptions,
        ignored: [
          "**/.venv/**",
          "**/data/**",
          "**/.git/**",
          "**/node_modules/**",
          "**/.next/**",
          "**/.next-thermal/**",
        ],
      };
    }
    return config;
  },
};

export default nextConfig;
