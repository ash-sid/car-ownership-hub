import { expect, test } from "@playwright/test";

const password = "a long passphrase 2026";

async function signUp(page: import("@playwright/test").Page) {
  await page.goto("/signup");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).last().click();
  await expect(page).toHaveURL(/\/garage$/);
}

test("add a car, mark a recall fixed, and the count drops", async ({ page }) => {
  await signUp(page);
  await page.getByRole("textbox", { name: "VIN", exact: true }).fill("1HGCM82633A004352");
  await page.getByRole("textbox", { name: /Nickname/ }).fill("Old Accord");
  await page.getByRole("button", { name: "Add to garage" }).click();
  await expect(page).toHaveURL(/\/garage\/\d+$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Old Accord");

  const heading = page.locator("#recalls");
  await expect(heading).toContainText("attention");
  const before = Number((await heading.textContent())!.match(/^(\d+) of/)![1]);
  expect(before).toBeGreaterThan(0);

  await page.getByLabel("Status of this recall on your car").first().selectOption("fixed");
  await expect(heading).toContainText(`${before - 1} of`);
  await page.reload();
  await expect(page.locator("#recalls")).toContainText(`${before - 1} of`);
});

test("switching an email kind off is remembered", async ({ page }) => {
  await signUp(page);
  await page.goto("/settings");
  const recalls = page.getByRole("switch", { name: /Recall alerts/ });
  await expect(recalls).toBeChecked();
  await recalls.click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("switch", { name: /Recall alerts/ })).not.toBeChecked();

  await page.getByRole("switch", { name: /All emails/ }).click();
  await expect(page.getByRole("switch", { name: /Complaint spikes/ })).toBeDisabled();
  await page.goto("/garage");
  await expect(page.getByText("Emails are switched off")).toBeVisible();
});

test("another account cannot open someone else's car", async ({ page, browser }) => {
  await signUp(page);
  await page.getByRole("textbox", { name: "VIN", exact: true }).fill("1HGCM82633A004352");
  await page.getByRole("button", { name: "Add to garage" }).click();
  await expect(page).toHaveURL(/\/garage\/\d+$/);
  const url = page.url();

  const other = await browser.newPage();
  await signUp(other);
  const res = await other.goto(url);
  expect(res?.status()).toBe(404);
  await other.close();
});
