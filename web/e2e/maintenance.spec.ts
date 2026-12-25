import { expect, test } from "@playwright/test";

test("track a service, log it, and see the status and an odometer error", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`);
  await page.getByLabel("Password").fill("a long passphrase 2026");
  await page.getByRole("button", { name: "Create account" }).last().click();
  await page.getByRole("textbox", { name: "VIN", exact: true }).fill("1HGCM82633A004352");
  await page.getByRole("button", { name: "Add to garage" }).click();
  await expect(page).toHaveURL(/\/garage\/\d+$/);

  await page.getByRole("link", { name: "Maintenance" }).click();
  await expect(page.getByText("Nothing tracked yet")).toBeVisible();

  const track = page.locator("form", { hasText: "Track a service" });
  await track.getByLabel("Every (months)").fill("6");
  await track.getByLabel("Last done on").fill("2024-01-15");
  await track.getByRole("button", { name: "Start tracking" }).click();
  await expect(page.getByText("Overdue")).toBeVisible();
  await expect(page.getByText("Oil change").first()).toBeVisible();

  const log = page.locator("form", { hasText: "Log a service" });
  await log.getByLabel("Odometer (km)").fill("150,000");
  await log.getByRole("button", { name: "Log service" }).click();
  await expect(page.getByText("On track")).toBeVisible();

  await page.getByRole("link", { name: "Odometer" }).click();
  await expect(page.getByText("150,000 km").first()).toBeVisible();
  await page.getByLabel("Odometer (km)").fill("100");
  await page.getByRole("button", { name: "Add reading" }).click();
  await expect(page.locator("form p[role=alert]")).toBeVisible();

  await page.getByRole("button", { name: "Delete reading" }).click();
  await expect(page.getByText("No readings yet.")).toBeVisible();

  await page.getByRole("link", { name: "Complaints" }).click();
  await expect(page.getByRole("heading", { name: "Recent jumps in complaints" })).toBeVisible();
});
