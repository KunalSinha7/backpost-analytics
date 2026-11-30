import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import { tanstackRouter } from "@tanstack/router-plugin/vite"
import react from "@vitejs/plugin-react-swc"
import { defineConfig } from "vite"

// Set by the dev-only `frontend` compose service (#97): the SPA calls relative
// /api URLs and Vite forwards them to the backend container, so the browser
// never needs to know the backend's address.
const proxyTarget = process.env.VITE_PROXY_TARGET

// https://vitejs.dev/config/
export default defineConfig({
  server: proxyTarget
    ? {
        host: "0.0.0.0",
        // Playwright reaches the dev server as http://frontend:5173.
        allowedHosts: ["frontend"],
        proxy: { "/api": { target: proxyTarget, changeOrigin: true } },
      }
    : undefined,
  build: {
    outDir: "../backend/app/frontend",
    emptyOutDir: true,
  },
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "./src"),
    },
  },
  plugins: [
    tanstackRouter({
      target: "react",
      autoCodeSplitting: true,
    }),
    react(),
    tailwindcss(),
  ],
})
