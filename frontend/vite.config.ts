/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { port: 5173, proxy: { "/api": process.env.LEDGERLENS_API ?? "http://localhost:8000" } },
  preview: { port: 4173, proxy: { "/api": process.env.LEDGERLENS_API ?? "http://localhost:8000" } },
  build: { chunkSizeWarningLimit: 1500 },
  test: { globals: true, environment: "jsdom", setupFiles: ["./src/test/setup.ts"], include: ["src/**/*.test.{ts,tsx}"], css: false },
});
