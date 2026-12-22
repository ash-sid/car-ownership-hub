import { defineConfig } from "@playwright/test";

// Runs against the Compose stack (docker compose up -d), not a dev server.
export default defineConfig({
  testDir: "e2e",
  use: { baseURL: process.env.WEB_URL ?? "http://localhost:3000" },
  reporter: "list",
});
