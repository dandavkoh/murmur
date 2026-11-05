import tailwindcss from "@tailwindcss/vite";
import basicSsl from "@vitejs/plugin-basic-ssl";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import { defineConfig } from "vitest/config";

import pkg from "./package.json" with { type: "json" };

const https = process.env.VITE_HTTPS === "1";
const apiTarget = process.env.VITE_API_TARGET ?? "http://localhost:8000";

export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  plugins: [
    react(),
    tailwindcss(),
    https && basicSsl(),
    VitePWA({
      // "prompt": an update never reloads the page by itself (it could cut a recording); see PwaHints.
      registerType: "prompt",
      includeAssets: ["favicon.svg", "apple-touch-icon.png"],
      manifest: {
        name: "Murmur",
        short_name: "Murmur",
        description: "Meeting transcripts and minutes",
        display: "standalone",
        start_url: "/",
        background_color: "#0B0B14",
        theme_color: "#0B0B14",
        icons: [
          { src: "pwa-192.png", sizes: "192x192", type: "image/png" },
          { src: "pwa-512.png", sizes: "512x512", type: "image/png" },
          { src: "pwa-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        // App shell only: the API (and its Swagger UI) must never be served from the service worker (cache or navigation fallback).
        navigateFallbackDenylist: [/^\/api\//, /^\/docs/, /^\/openapi\.json/],
        globPatterns: ["**/*.{js,css,html,svg,png,woff2}"],
        // Cyrillic/Greek/Vietnamese font subsets load only for such glyphs (unicode-range); no need to precache.
        globIgnores: ["**/*-{cyrillic,cyrillic-ext,greek,greek-ext,vietnamese}-*.woff2"],
      },
    }),
  ],
  server: {
    // SSE works through the proxy as long as nothing buffers; http-proxy streams by default.
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true },
      // Swagger UI, linked from Settings → API access.
      "/docs": { target: apiTarget, changeOrigin: true },
      "/openapi.json": { target: apiTarget, changeOrigin: true },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
