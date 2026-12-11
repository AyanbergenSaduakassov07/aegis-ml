import { defineConfig, devices } from "@playwright/test";
import { E2E_DATABASE_URL } from "./e2e/env";

// e2e against the live API: Playwright starts uvicorn (real Postgres, MLflow, BentoML) and Vite, and stops both after.
const apiPort = process.env.AEGIS_API_PORT ?? "8000";

export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e-output/test-results",
  reporter: [["list"], ["html", { outputFolder: "e2e-output/report", open: "never" }]],
  timeout: 300_000,
  expect: { timeout: 15_000 },
  workers: 1,
  globalSetup: "./e2e/global-setup.ts",
  globalTeardown: "./e2e/global-teardown.ts",
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      command: `uv run uvicorn aegis.api.app:app --host 127.0.0.1 --port ${apiPort}`,
      cwd: "../backend",
      env: { AEGIS_DATABASE_URL: E2E_DATABASE_URL },
      url: `http://127.0.0.1:${apiPort}/healthz`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "pnpm exec vite --host 127.0.0.1",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
    },
  ],
});
