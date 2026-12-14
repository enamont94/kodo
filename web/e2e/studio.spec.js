import { test, expect } from "@playwright/test";
test("branch, diff, preview, revert", async ({ page }, testInfo) => {
  await page.goto("/");
  await expect(page.getByText("Démo locale")).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("studio.png") });
  await page.getByText("Modifier le titre").click();
  await page.getByLabel("Lancer la mission").click();
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await page.getByText("Diff", { exact: true }).click();
  await expect(page.getByText("+<h1>Bienvenue</h1>")).toBeVisible();
  await page.getByText("Aperçu", { exact: true }).click();
  await expect(page.frameLocator("iframe").getByRole("heading")).toHaveText(
    "Bienvenue",
  );
  await page.getByText("Fichiers", { exact: true }).click();
  await page.getByText("index.html", { exact: true }).click();
  await expect(page.locator(".explore pre")).toContainText(
    "<h1>Bienvenue</h1>",
  );
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByText("Annuler par revert").click();
  await expect(page.locator("h2")).toContainText("Annuler");
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await page.getByText("Diff", { exact: true }).click();
  await expect(page.getByText("+<h1>Bonjour</h1>")).toBeVisible();
});
test("mobile navigation", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("Démo locale")).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("mobile.png") });
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(390);
  await page.getByLabel("Menu").click();
  await page.getByText("Fournisseurs IA").click();
  await expect(page.getByRole("dialog")).toBeVisible();
});
