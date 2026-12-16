import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// The engine serves the built files (dist/) itself: index.html at "/" and everything else under "/ui/".
// `npm run dev` runs the UI on :5174 and forwards API calls to a running engine.
export default defineConfig({
  base: "/ui/",
  plugins: [react(), tailwindcss()],
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
  server: { port: 5174, proxy: { "/api": process.env.KERNELAGENT_URL || "http://127.0.0.1:8010" } },
});
