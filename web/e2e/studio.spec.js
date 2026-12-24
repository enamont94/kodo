// End-to-end on the real demo stack (demo.sh): FastAPI, worker and a local Git
// repository. Nothing is mocked.
import { expect, test } from "@playwright/test";
test("routing, local commit, diff, preview, code and revert", async ({
  page,
  request,
}, testInfo) => {
  expect(await (await request.get("/api/health")).json()).toEqual({
    service: "app",
    ok: true,
  });
  for (const url of [
    "/studio",
    "/api/docs",
    "/api/openapi.json",
    "/api/unknown",
    "/api/repos/secrets",
  ])
    expect((await request.get(url)).status()).toBe(404);
  const home = await request.get("/");
  expect(home.headers()["content-security-policy"]).toContain(
    "frame-ancestors 'none'",
  );
  expect(home.headers()["x-content-type-options"]).toBe("nosniff");
  const status = await (await request.get("/api/status")).json();
  expect(status.ready).toBe(true);
  await page.goto("/");
  await expect(page.getByText("Démo locale")).toBeVisible();
  await expect(page.locator(".intro")).toHaveCSS("animation-name", "rise");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator(".intro")).toHaveCSS("animation-name", "none");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.getByRole("button", { name: /Paramètres/ }).click();
  await page.getByText("État des services").click();
  await expect(page.getByRole("heading", { name: "Connexion" })).toBeVisible();
  // Already signed in: the diagnostics asked for in the settings are unfolded.
  await expect(page.locator('[data-check="database"].ok')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("connect.png") });
  await page.getByText("Entrer dans le studio").click();
  await expect(page.getByText("Modifier le titre")).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("studio.png") });
  await page.getByText("Modifier le titre").click();
  await page.getByLabel("Lancer la mission").click();
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await page.getByLabel("Diff, fichiers, graphe et terminal").click();
  const panel = page.locator(".inspector");
  await panel.getByRole("tab", { name: "Graphe" }).click();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("graph.png") });
  await panel.getByRole("tab", { name: "Diff" }).click();
  await expect(page.getByText("+<h1>Bienvenue</h1>")).toBeVisible();
  await panel.getByRole("tab", { name: "Aperçu" }).click();
  await expect(page.frameLocator("iframe").getByRole("heading")).toHaveText(
    "Bienvenue",
  );
  await panel.getByRole("tab", { name: "Fichiers" }).click();
  await panel.locator(".tree").getByText("index.html", { exact: true }).click();
  await expect(page.locator(".monaco-editor .view-lines")).toContainText(
    "Bienvenue",
  );
  await panel.getByRole("tab", { name: "Terminal" }).click();
  await expect(page.locator(".xterm")).toBeVisible();
  await page.getByText("Annuler par revert").click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Préparer le revert" })
    .click();
  await expect(page.locator("h2.bubble")).toContainText("Annuler");
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await page.getByLabel("Diff, fichiers, graphe et terminal").click();
  await panel.getByRole("tab", { name: "Diff" }).click();
  await expect(page.getByText("+<h1>Bonjour</h1>")).toBeVisible();
});
test("mobile chat, reload, graph, theme and PWA", async ({
  page,
  request,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByText("Modifier le titre")).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("mobile.png") });
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(390);
  await page.getByLabel("Menu").click();
  await page.getByRole("button", { name: /Paramètres/ }).click();
  const settings = page.getByRole("dialog");
  await expect(settings).toBeVisible();
  await settings.getByRole("button", { name: "Clair" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await settings.getByRole("button", { name: "Sombre" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByLabel("Fermer", { exact: true }).click();
  await page
    .getByLabel("Mission", { exact: true })
    .fill("Remplace Bonjour par Bienvenue sur Kodo");
  await page.getByLabel("Lancer la mission").click();
  await page.waitForURL(/job=/);
  await page.reload();
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await page.getByLabel("Diff, fichiers, graphe et terminal").click();
  await page.getByRole("tab", { name: "Graphe" }).click();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("mobile-graph.png") });
  await page.getByRole("tab", { name: "Diff" }).click();
  await expect(page.getByText("+<h1>Bienvenue sur Kodo</h1>")).toBeVisible();
  const job = await (
    await request.get(
      "/api/jobs/" + new URL(page.url()).searchParams.get("job"),
    )
  ).json();
  expect(job.state).toBe("pushed");
  console.log("Mobile Git", job.sha);
  await testInfo.attach("mobile-git", {
    body: JSON.stringify({
      sha: job.sha,
      head: job.head,
      base: job.base,
      diff: job.diff,
    }),
    contentType: "application/json",
  });
  const manifest = await (await request.get("/manifest.webmanifest")).json();
  expect(manifest.display).toBe("standalone");
  for (const icon of manifest.icons)
    expect((await request.get(icon.src)).headers()["content-type"]).toBe(
      "image/png",
    );
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
});
