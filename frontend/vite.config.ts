import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Pas de rewrite : le backend expose déjà ses routes sous /api.
      // /api/datasets/import → http://api:8000/api/datasets/import
      "/api": {
        target: "http://api:8000",
        changeOrigin: true,
      },
    },
  },
});
