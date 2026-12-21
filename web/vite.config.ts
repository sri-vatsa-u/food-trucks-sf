import { defineConfig } from "vite";

// In development the Vite server (port 5173) forwards API calls to the FastAPI app on
// port 8000, so the browser sees a single origin, exactly as in production.
const API_TARGET = "http://localhost:8000";

export default defineConfig({
  server: {
    proxy: {
      "/api": API_TARGET,
      "/health": API_TARGET,
      "/ready": API_TARGET,
      "/docs": API_TARGET,
      "/openapi.json": API_TARGET,
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
