import path from "node:path";
import { defineConfig, devices } from "playwright/test";

const baseURL = "http://127.0.0.1:8015";

export default defineConfig({
  testDir: "./e2e-integration",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  reporter: "list",
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    launchOptions: { args: ["--enable-unsafe-swiftshader"] },
  },
  projects: [{ name: "chromium-integration", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "uv run --locked python -m tests.e2e_server",
    cwd: path.resolve(__dirname, "../api"),
    url: `${baseURL}/health`,
    reuseExistingServer: false,
    timeout: 90_000,
  },
});
