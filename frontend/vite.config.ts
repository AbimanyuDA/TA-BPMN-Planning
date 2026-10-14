import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8100";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    // Bound to loopback: the backend exposes the local filesystem to this page.
    host: "127.0.0.1",
    port: 5180,
    strictPort: true,
    proxy: { "/api": backendUrl, "/docs": backendUrl, "/openapi.json": backendUrl },
  },
  preview: {
    host: "127.0.0.1",
    port: 5180,
    strictPort: true,
    proxy: { "/api": backendUrl, "/docs": backendUrl, "/openapi.json": backendUrl },
  },
});
