import { defineConfig } from "@playwright/test";

/** Runs against `make dev` in demo mode. Every order in these tests is simulated. */
export default defineConfig({
  testDir: "tests/e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  retries: process.env.CI ? 1 : 0,
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
});
