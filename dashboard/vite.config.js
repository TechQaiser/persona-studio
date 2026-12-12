import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import pkg from "./package.json" with { type: "json" };

export default defineConfig({
  plugins: [react()],
  // Relative asset paths, so one build works at the engine's root and under
  // a GitHub Pages sub-path.
  base: "./",
  define: { __APP_VERSION__: JSON.stringify(pkg.version) },
  server: { port: 5173, open: true },
});
