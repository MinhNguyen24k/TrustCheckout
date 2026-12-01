import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// TrustCheckout Frontend — Vite config (Phase 1 skeleton).
// Dev server runs on port 5173, matching the Shadcn Admin template
// Alan runs locally. The API base URL is read from VITE_API_URL
// (see .env.example); no proxy is configured in Phase 1.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    port: 5173,
    host: true,
  },
  preview: {
    port: 4173,
  },
});
