import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

const backendUrl = process.env.BACKEND_URL ?? "http://127.0.0.1:8100";
// xfwd passes the real client address on, so the backend's loopback check still means something
// if Vite is ever started with --host.
const toBackend = { target: backendUrl, changeOrigin: true, xfwd: true };
const proxy = { "/api": toBackend, "/docs": toBackend, "/openapi.json": toBackend };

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
    proxy,
  },
  preview: {
    host: "127.0.0.1",
    port: 5180,
    strictPort: true,
    proxy,
  },
});
