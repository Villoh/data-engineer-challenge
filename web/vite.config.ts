import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Dev only: mirrors nginx.conf, /api/v1/... -> http://localhost:5000/v1/... (the API published by compose).
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: "http://localhost:5000", rewrite: (path) => path.replace(/^\/api/, "") } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
  },
});
