import { expect, test } from "@playwright/test";

const password = "a long passphrase 2026";
const email = () => `e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`;

test("a signed-out visitor is sent to sign in and returned afterwards", async ({ page }) => {
  const address = email();
  await page.goto("/signup");
  await page.getByLabel("Email").fill(address);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).last().click();
  await expect(page).toHaveURL(/\/garage$/);
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();

  await page.goto("/garage");
  await expect(page).toHaveURL(/\/login\?next=%2Fgarage/);
  await page.getByLabel("Email").fill(address);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await expect(page).toHaveURL(/\/garage$/);
  await expect(page.getByRole("heading", { name: "Your garage" })).toBeVisible();
});

test("saving a car from a result goes through sign-up and adds it", async ({ page }) => {
  await page.goto("/check?make=Honda&model=Civic&year=2021");
  await page.getByRole("link", { name: "Create a free account" }).click();
  await page.getByLabel("Email").fill(email());
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).last().click();
  await expect(page).toHaveURL(/\/garage\/\d+$/);
});

test("wrong password is explained beside the form", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Email").fill("nobody@example.com");
  await page.getByLabel("Password").fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).last().click();
  await expect(page.locator("form p[role=alert]")).toHaveText("Wrong email or password.");
});

test("a bad next parameter is ignored", async ({ page }) => {
  await page.goto("/signup?next=https%3A%2F%2Fevil.example");
  await page.getByLabel("Email").fill(email());
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Create account" }).last().click();
  await expect(page).toHaveURL(/^https?:\/\/localhost(:\d+)?\/garage$/);
});
