import { defineConfig } from "vitest/config";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const packages = (name: string) => path.resolve(__dirname, `../../packages/${name}/src`);

// Mêmes alias que vite.config.ts (tests sans le serveur de dev ni ses plugins).
export default defineConfig({
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@voyara/ui": packages("ui"),
      "@voyara/api": packages("api"),
      "@voyara/auth": packages("auth"),
      "@voyara/i18n": packages("i18n"),
    },
  },
  test: {
    environment: "node",
    // packages/api/src/env.ts lit process.env.NEXT_PUBLIC_* hors de Vite (cas des tests).
    env: { NEXT_PUBLIC_API_URL: "/api", NEXT_PUBLIC_ADMIN_URL: "/admin" },
  },
});
