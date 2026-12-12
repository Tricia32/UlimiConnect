/// <reference types="vitest" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the API is proxied, so the browser talks to one origin and the
// Django CORS settings need no change. Set VITE_API_BASE_URL for other deployments
// (or API_HOST via Render Blueprint fromService).
if (!process.env.VITE_API_BASE_URL && process.env.API_HOST) {
  const host = process.env.API_HOST.trim().replace(/^https?:\/\//, "").replace(/\/$/, "");
  if (host) {
    process.env.VITE_API_BASE_URL = `https://${host}/api/v1`;
  }
}

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.API_PROXY_TARGET ?? "http://127.0.0.1:8000", changeOrigin: true } },
  },
  build: { target: "es2020", sourcemap: false },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    // Generous limits so the workflow tests do not fail on a slow or busy machine.
    testTimeout: 20000,
  },
});
