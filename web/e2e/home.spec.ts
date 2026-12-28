import { expect, test } from "@playwright/test";

test("the home page explains the product and shows what is loaded", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Did anyone tell you about that recall?");
  await expect(page.getByText("recalls tracked")).toBeVisible();
  await expect(page.getByRole("heading", { name: "What you get" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "How it works" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Create a free account" })).toHaveAttribute("href", "/signup");
});

test("the search box stays usable by keyboard on the dark banner", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel(/Vehicle identification number/).focus();
  await expect(page.getByLabel(/Vehicle identification number/)).toBeFocused();
});
