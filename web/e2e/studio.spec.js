import { test, expect } from "@playwright/test";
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
  ])
    expect((await request.get(url)).status()).toBe(404);
  const status = await (await request.get("/api/status")).json();
  expect(status.ready).toBe(true);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Connexion" })).toBeVisible();
  await expect(page.locator('[data-check="database"].ok')).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("connect.png") });
  await page.getByText("Entrer dans le studio").click();
  await expect(page.getByText("Démo locale")).toBeVisible();
  await expect(page.locator(".hero .mark")).toHaveCSS("animation-name", "kodo-enter");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator(".hero .mark")).toHaveCSS("animation-name", "none");
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("studio.png") });
  await page.getByText("Modifier le titre").click();
  await page.getByLabel("Lancer la mission").click();
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("graph.png") });
  const panel = page.locator(".inspector");
  await panel.getByText("Diff", { exact: true }).click();
  await expect(page.getByText("+<h1>Bienvenue</h1>")).toBeVisible();
  await panel.getByText("Aperçu", { exact: true }).click();
  await expect(page.frameLocator("iframe").getByRole("heading")).toHaveText(
    "Bienvenue",
  );
  await panel.getByText("Fichiers", { exact: true }).click();
  await panel.getByText("index.html", { exact: true }).click();
  await expect(page.locator(".monaco-editor .view-lines")).toContainText(
    "Bienvenue",
  );
  await panel.getByText("Terminal", { exact: true }).click();
  await expect(page.locator(".xterm")).toBeVisible();
  page.on("dialog", (dialog) => dialog.accept());
  await page.getByText("Annuler par revert").click();
  await expect(page.locator("h2")).toContainText("Annuler");
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await panel.getByText("Diff", { exact: true }).click();
  await expect(page.getByText("+<h1>Bonjour</h1>")).toBeVisible();
});
test("mobile chat, reload, graph, theme and PWA", async ({
  page,
  request,
}, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByText("Entrer dans le studio").click();
  await expect(page.getByText("Modifier le titre")).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("mobile.png") });
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(390);
  await page.getByLabel("Menu").click();
  await page.getByText("Fournisseurs IA").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByLabel("Fermer", { exact: true }).click();
  await page.getByLabel("Masquer le panneau").click();
  await page.getByLabel("Changer le thème").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.getByLabel("Changer le thème").click();
  await page
    .getByLabel("Mission", { exact: true })
    .fill("Remplace Bonjour par Bienvenue sur Kodo");
  await page.getByLabel("Lancer la mission").click();
  await page.waitForURL(/job=/);
  await page.reload();
  await page.getByText("Entrer dans le studio").click();
  await expect(page.getByText("Annuler par revert")).toBeVisible();
  await page.getByText("Graphe", { exact: true }).click();
  await expect(page.locator(".react-flow__node").first()).toBeVisible();
  await page.waitForTimeout(600);
  await page.screenshot({ path: testInfo.outputPath("mobile-graph.png") });
  await page.locator("nav").getByText("Diff").click();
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
  expect(
    (await (await request.get("/manifest.webmanifest")).json()).display,
  ).toBe("standalone");
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true));
});
