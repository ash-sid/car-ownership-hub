import { expect, test } from "@playwright/test";

test("look up a car by make, model and year without an account", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("tab", { name: "Make, model and year" }).click();
  await page.getByRole("textbox", { name: "Make" }).fill("Honda");
  await page.getByRole("textbox", { name: "Model" }).fill("Civic");
  await page.getByRole("textbox", { name: "Year" }).fill("2021");
  await page.getByRole("button", { name: "Check", exact: true }).click();

  await expect(page.getByRole("heading", { level: 1 })).toContainText("2021");
  await expect(page.getByRole("heading", { name: "Owner complaints" })).toBeVisible();
  await expect(page.getByText("Check your exact car")).toBeVisible();
  await expect(page.getByRole("link", { name: /Honda recall lookup/ })).toHaveAttribute(
    "href",
    "https://owners.honda.com/service-maintenance/recalls",
  );
  await expect(page.getByRole("link", { name: "Create a free account" })).toBeVisible();
});

test("a malformed VIN is rejected beside the field", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel(/Vehicle identification number/).fill("1HGCM82633A00435");
  await page.getByRole("button", { name: "Check this car" }).click();
  await expect(page.locator("p[role=alert]")).toContainText("17 characters");
  await expect(page).toHaveURL("/");
});

test("a VIN lookup shows the decoded car", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel(/Vehicle identification number/).fill("1hgcm82633a004352");
  await page.getByRole("button", { name: "Check this car" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("2003 HONDA Accord");
});
