import path from "node:path";
import { defineConfig, type Plugin } from "vitest/config";
import react from "@vitejs/plugin-react";
import { tokensToCss } from "./src/design/tokens";

/** Serves `src/design/tokens.json` as CSS custom properties (`import "virtual:advisu-tokens.css"`). */
function designTokens(): Plugin {
  const id = "virtual:advisu-tokens.css";
  const resolved = `\0${id}`;
  const source = path.resolve(__dirname, "src/design/tokens.json");
  return {
    name: "advisu-design-tokens",
    resolveId: (request) => (request === id ? resolved : null),
    load(request) {
      if (request !== resolved) return null;
      this.addWatchFile(source);
      return tokensToCss();
    },
    handleHotUpdate({ file, server }) {
      if (file === source) server.restart();
    },
  };
}

export default defineConfig({
  plugins: [designTokens(), react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    rollupOptions: {
      output: {
        // Long-lived vendor chunks: the shell (React + router) changes rarely and is cached
        // across deploys; markdown/maths and the spreadsheet writer load only when needed.
        manualChunks(id) {
          if (!id.includes("node_modules")) return undefined;
          if (/[\\/](react|react-dom|react-router|react-router-dom|scheduler|@remix-run)[\\/]/.test(id)) return "react";
          if (/[\\/](katex|rehype-katex|remark-math)[\\/]/.test(id)) return "math";
          if (/[\\/]xlsx[\\/]/.test(id)) return "xlsx";
          return undefined;
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
  server: {
    port: 5173,
    strictPort: false,
  },
});
