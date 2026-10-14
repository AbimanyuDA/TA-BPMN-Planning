import { defineConfig, devices } from "@playwright/test";

// E2E runs its own backend (port 8101, against the neo4j-test container) and Vite (5181),
// so it never touches the dev database or a dev server that is already running.
const BACKEND_PORT = 8101;
const FRONTEND_PORT = 5181;

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${FRONTEND_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chrome", use: { ...devices["Desktop Chrome"], channel: "chrome" } }],
  webServer: [
    {
      // The real app with a scripted language model, see backend/tests/e2e_app.py.
      command: `uv run uvicorn tests.e2e_app:create --factory --host 127.0.0.1 --port ${BACKEND_PORT}`,
      cwd: "../backend",
      url: `http://127.0.0.1:${BACKEND_PORT}/api/v1/health`,
      env: {
        NEO4J_URI: "bolt://127.0.0.1:7688",
        NEO4J_USER: "neo4j",
        NEO4J_PASSWORD: "test-password",
        CORS_ORIGINS: `http://127.0.0.1:${FRONTEND_PORT}`,
      },
      reuseExistingServer: false,
    },
    {
      command: `pnpm exec vite --port ${FRONTEND_PORT}`,
      url: `http://127.0.0.1:${FRONTEND_PORT}`,
      env: { BACKEND_URL: `http://127.0.0.1:${BACKEND_PORT}` },
      reuseExistingServer: false,
    },
  ],
});
