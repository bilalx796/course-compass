import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Build contract and dev proxy: docs/spec.md → Hosting and deploy.
export default defineConfig({
  base: "/",
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
