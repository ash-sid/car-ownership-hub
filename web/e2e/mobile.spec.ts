import { expect, test } from "@playwright/test";

test.use({ viewport: { width: 320, height: 640 } });

for (const path of ["/", "/login", "/signup"]) {
  test(`${path} does not scroll sideways on a small phone`, async ({ page }) => {
    await page.goto(path);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
}

test("a signed-in header fits on a small phone", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}-${Math.floor(Math.random() * 1e6)}@example.com`);
  await page.getByLabel("Password").fill("a long passphrase 2026");
  await page.getByRole("button", { name: "Create account" }).last().click();
  await expect(page).toHaveURL(/\/garage$/);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
