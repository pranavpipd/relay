import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

/**
 * Stack-aware dev config so we can run two parallel demo instances side-by-side.
 *
 *   Stack A (default):  npm run dev                        → :5173 → :8000
 *   Stack B (warm):     VITE_PORT=5174 \
 *                        VITE_BACKEND_DIRECT=http://localhost:8001 \
 *                        npm run dev                       → :5174 → :8001
 *
 * VITE_BACKEND_DIRECT is also exposed to the browser as `import.meta.env`,
 * so the SSE fetches in `api/client.ts` point at the right backend
 * automatically.
 */
export default defineConfig({
  plugins: [react()],
  server: {
    port: Number(process.env.VITE_PORT ?? 5173),
    proxy: {
      "/api": {
        target: process.env.VITE_BACKEND_DIRECT ?? "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
