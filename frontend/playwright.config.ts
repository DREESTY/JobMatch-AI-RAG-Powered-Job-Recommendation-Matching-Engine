import { defineConfig, devices } from "@playwright/test";

/** Runs against an application that is already up, e.g. via `docker compose up`. */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  // The outbox with the last email of the server is shared.
  workers: 1,
  expect: { timeout: 20_000 },
  retries: process.env.CI ? 1 : 0,
  // In CI, failures also appear as annotations of the run.
  reporter: process.env.CI ? [["list"], ["github"]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    // For example PLAYWRIGHT_CHANNEL=chrome uses an installed browser.
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
  },
  projects: [{ name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 } } }],
});
