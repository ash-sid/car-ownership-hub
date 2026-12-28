import { expect, test } from "@playwright/test";

const password = "a long passphrase 2026";

test("a make, model and year lookup shows the Infiniti Q50 turbo warranty extension", async ({ page }) => {
  await page.goto("/check?make=Infiniti&model=Q50&year=2017");

  await expect(page.getByRole("heading", { name: "Possible free repairs" })).toBeVisible();
  await expect(page.getByText("May be a free-repair program")).toBeVisible();
  await expect(page.getByText(/turbocharger/).first()).toBeVisible();
  await expect(page.getByText("Ask a dealer to check your VIN.")).toBeVisible();
  await expect(page.getByRole("link", { name: /NHTSA's copy/ })).toHaveAttribute(
    "href",
    "https://static.nhtsa.gov/odi/tsbs/2025/MC-11014069-0001.pdf",
  );
});

test("a year the program does not cover shows no free repairs", async ({ page }) => {
  await page.goto("/check?make=Infiniti&model=Q50&year=2019");

  await expect(page.getByRole("heading", { level: 1 })).toContainText("2019");
  await expect(page.getByRole("heading", { name: "Possible free repairs" })).toHaveCount(0);
});

test("a saved Infiniti Q50 shows the program on its car page", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).last().click();
  await expect(page).toHaveURL(/\/garage$/);

  await page.getByRole("button", { name: "Make, model and year" }).click();
  await page.getByLabel("Make", { exact: true }).fill("Infiniti");
  await page.getByLabel("Model", { exact: true }).fill("Q50");
  await page.getByLabel("Year", { exact: true }).fill("2017");
  await page.getByRole("button", { name: "Add to garage" }).click();
  await expect(page).toHaveURL(/\/garage\/\d+$/);

  await expect(page.getByRole("heading", { name: "Possible free repairs" })).toBeVisible();
  await expect(page.getByText("May be a free-repair program")).toBeVisible();
});
