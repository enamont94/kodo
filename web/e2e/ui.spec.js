// Interface tests: the API is entirely MOCKED (see fixtures.js). They prove how
// the UI reacts to the contract, not that the server, Gemini or GitHub work.
import { expect, test } from "@playwright/test";
import {
  DIFF,
  ID,
  NEXT,
  REPO,
  job,
  mock,
  review,
  steps,
  studio,
} from "./fixtures.js";

const phone = { width: 390, height: 844 };
const mission = (page) => page.getByLabel("Mission", { exact: true });
const shot = async (page, name) => {
  if (!process.env.KODO_SHOTS || test.info().project.name !== "ui") return;
  await page.waitForTimeout(450);
  await page.screenshot({ path: `${process.env.KODO_SHOTS}/${name}.png` });
};
/** No element may stick out of the page, except inside its own scroller. */
async function fits(page) {
  const wide = await page.evaluate(() => {
    const scrolls = (n) => {
      for (let p = n.parentElement; p; p = p.parentElement) {
        const s = getComputedStyle(p);
        if (
          /auto|scroll|hidden/.test(s.overflowX) &&
          p !== document.body &&
          p !== document.documentElement
        )
          return true;
      }
      return false;
    };
    return [...document.querySelectorAll("body *")]
      .filter(
        (n) =>
          n.getBoundingClientRect().right > innerWidth + 1 &&
          !scrolls(n) &&
          !n.closest(".sr"),
      )
      .map((n) => n.className || n.tagName);
  });
  expect(wide).toEqual([]);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(page.viewportSize().width);
}
test.use({ viewport: phone, colorScheme: "light" });

test("[API simulée] consentement demandé avant le premier envoi", async ({
  page,
}) => {
  const server = await mock(page, { studio: studio({}, false) });
  await page.goto("/");
  await expect(page.getByLabel("Branche : main")).toBeVisible();
  await shot(page, "mobile-light-home");
  await mission(page).fill("Corrige le total du panier");
  await page.getByLabel("Lancer la mission").click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toContainText("Google Gemini");
  await expect(sheet).toContainText("améliorer ses produits");
  await expect(sheet).toContainText(".env");
  await shot(page, "mobile-light-consent");
  await sheet.getByText("Pas maintenant").click();
  expect(server.calls).toEqual([]);
  await expect(mission(page)).toHaveValue("Corrige le total du panier");
  await page.getByLabel("Lancer la mission").click();
  await page.getByText("Autoriser ce dépôt").click();
  await expect(page.locator("h2.bubble")).toHaveText(
    "Corrige le total du panier",
  );
  expect(server.calls[0]).toEqual(["/consent", { repo: REPO, share: true }]);
  const [path, body] = server.calls[1];
  expect(path).toBe("/jobs");
  expect(body).toMatchObject({ repo: REPO, branch: "main", ask: false });
  expect(body).not.toHaveProperty("model");
});

test("[API simulée] un 412 du serveur rouvre le consentement puis renvoie", async ({
  page,
}) => {
  let refused = false;
  const server = await mock(page, {
    post(path) {
      if (path !== "/jobs" || refused) return;
      refused = true;
      return { status: 412, body: { detail: "Partage requis" } };
    },
  });
  await page.goto("/");
  await mission(page).fill("Corrige le total du panier");
  await page.getByLabel("Lancer la mission").click();
  await page.getByText("Autoriser ce dépôt").click();
  await expect(page.locator("h2.bubble")).toBeVisible();
  expect(server.calls.map(([p]) => p)).toEqual(["/jobs", "/consent", "/jobs"]);
});

test("[API simulée] mission en cours : phase, plan, activité, arrêt", async ({
  page,
}) => {
  const server = await mock(page, {
    jobs: { [ID]: job({ answer: "Je borne la remise" }) },
    studio: studio({
      history: [
        {
          id: ID,
          state: "running",
          repo: REPO,
          branch: "main",
          prompt: job().prompt,
          updated: Date.now() / 1000,
        },
        {
          id: NEXT,
          state: "review",
          repo: REPO,
          branch: "main",
          prompt: "Traduire la page contact",
          updated: Date.now() / 1000 - 4000,
        },
        {
          id: "c".repeat(32),
          state: "failed",
          repo: REPO,
          branch: "main",
          prompt: "Migrer vers Node 24",
          updated: Date.now() / 1000 - 90000,
        },
      ],
    }),
  });
  await page.goto("/?job=" + ID);
  await expect(page.locator(".phase")).toContainText("Exécution des tests");
  await expect(page.locator(".phase")).toContainText("continue sur le serveur");
  await expect(page.locator(".plan")).toContainText("2/3");
  await expect(page.locator(".streaming")).toContainText("Je borne la remise");
  const row = page.getByRole("button", { name: /Recherche « applyDiscount »/ });
  await row.click();
  await expect(page.locator(".feed")).toContainText("src/cart/total.test.ts:4");
  await row.click();
  await shot(page, "mobile-light-running");
  await fits(page);
  await page.getByLabel("Menu").click();
  const menu = page.getByRole("dialog");
  await expect(menu.locator(".dot.run")).toBeVisible();
  await expect(menu).toContainText("À valider");
  await expect(menu).toContainText("62 / 250");
  await shot(page, "mobile-light-tasks");
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await page.getByLabel("Arrêter la mission").click();
  await expect.poll(() => server.calls.at(-1)?.[0]).toBe(`/jobs/${ID}/stop`);
});

test("[API simulée] relecture : fichiers, tests non exécutés, diff, approbation", async ({
  page,
}) => {
  const server = await mock(page, { jobs: { [ID]: review() } });
  await page.goto("/?job=" + ID);
  await expect(page.getByText("Tests non exécutés")).toBeVisible();
  await expect(page.getByText("Tests réussis")).toHaveCount(0);
  await expect(page.locator(".filesCard")).toContainText("+5");
  await shot(page, "mobile-light-review");
  await fits(page);
  await page
    .locator(".filesCard")
    .getByRole("button", { name: /total\.ts/ })
    .click();
  await expect(
    page.getByText("+  return round(Math.max(0, sum - discount));"),
  ).toBeVisible();
  await expect(page.locator('.dl.add .ln[data-n="12"]')).toHaveCount(1);
  const area = page.locator(".diffScroll").first();
  // Approved from a phone: long lines wrap, nothing is hidden off screen.
  expect(await area.evaluate((n) => n.scrollWidth <= n.clientWidth)).toBe(true);
  await fits(page);
  await shot(page, "mobile-light-diff");
  await page.getByLabel("Fermer le panneau").click();
  await page.getByText("Approuver et ouvrir une PR").click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toContainText("une PR vers main.");
  await expect(sheet).toContainText("n’ont pas été exécutés");
  await shot(page, "mobile-light-confirm");
  await sheet.getByRole("button", { name: "Annuler" }).click();
  expect(server.calls).toEqual([]);
  await page.getByText("Approuver et ouvrir une PR").click();
  server.jobs[ID] = review({
    state: "pr_open",
    url: "https://github.com/acme/boutique-en-ligne/pull/128",
    head: "kodo/total-panier",
    sha: "4f2c9ab81d",
    pr_status: {
      state: "open",
      mergeable: true,
      checks: "success",
      detail: "3 contrôle(s) réussis",
      deployment: "Preview · success",
    },
  });
  await page.getByRole("button", { name: "Ouvrir la PR" }).click();
  await expect(page.locator(".prCard")).toContainText("Pull request #128");
  await expect(page.locator(".prCard")).toContainText("→ main");
  await expect(page.locator(".prCard")).toContainText("Réussie");
  for (const name of ["Fusionner", "Actualiser", "Fermer la PR"])
    await expect(page.getByRole("button", { name, exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /revert/i })).toHaveCount(0);
  await shot(page, "mobile-light-pr");
});

test("[API simulée] publication refusée : l’erreur et les actions restent", async ({
  page,
}) => {
  await mock(page, {
    jobs: {
      [ID]: review({ error: "Conflit Git avec main sur src/cart/total.ts." }),
    },
  });
  await page.goto("/?job=" + ID);
  await expect(
    page.getByRole("alert").filter({ hasText: "publication a été refusée" }),
  ).toContainText("Conflit Git");
  await expect(page.getByText("Approuver et ouvrir une PR")).toBeEnabled();
});

test("[API simulée] pause quota : reprise automatique annoncée puis suivie", async ({
  page,
}) => {
  await page.clock.install();
  const server = await mock(page, {
    jobs: {
      [ID]: job({
        state: "paused",
        phase: undefined,
        wait_reason: "quota",
        resume_at: Date.now() / 1000 + 3600,
        steps: steps().slice(0, 5),
      }),
    },
  });
  await page.goto("/?job=" + ID);
  await expect(page.getByText("Quota Gemini gratuit épuisé")).toBeVisible();
  await expect(page.locator(".notice.wait")).toContainText(
    /Reprise automatique (demain )?à \d\d:\d\d/,
  );
  await page.clock.runFor(1000);
  await shot(page, "mobile-light-quota");
  server.jobs[ID] = job();
  await page.clock.runFor(21000);
  await expect(page.locator(".phase")).toContainText("Exécution des tests");
});

test("[API simulée] échec : le vrai message du serveur et un nouvel essai", async ({
  page,
}) => {
  const server = await mock(page, {
    jobs: {
      [ID]: job({
        state: "failed",
        phase: undefined,
        plan: [],
        error: "Gemini a refusé la requête (400).",
      }),
    },
    post: (path, _, s) => {
      if (!path.endsWith("/retry")) return;
      s.jobs[NEXT] = job({ id: NEXT });
      return { body: { id: NEXT } };
    },
  });
  await page.goto("/?job=" + ID);
  await expect(
    page.getByRole("alert").filter({ hasText: "n’a pas abouti" }),
  ).toContainText("Gemini a refusé la requête (400).");
  await shot(page, "mobile-light-failed");
  await page.getByText("Réessayer").click();
  await expect(page).toHaveURL(new RegExp("job=" + NEXT));
  await expect(page.locator(".phase")).toBeVisible();
  expect(server.calls[0][0]).toBe(`/jobs/${ID}/retry`);
  await page.goBack();
  await expect(page.getByText("n’a pas abouti")).toBeVisible();
});

test("[API simulée] graphe : branches parallèles, détail, vue conservée", async ({
  page,
}) => {
  const server = await mock(page, { jobs: { [ID]: job() } });
  await page.goto("/?job=" + ID);
  await page.getByLabel("Diff, fichiers, graphe et terminal").click();
  await page.getByRole("tab", { name: "Graphe" }).click();
  await expect(page.locator(".react-flow__node")).toHaveCount(7);
  await expect(page.locator(".react-flow__edge")).toHaveCount(7);
  const at = async (id) =>
    await page.locator(`.react-flow__node[data-id="${id}"]`).boundingBox();
  const [a, b] = [await at("read1"), await at("search1")];
  expect(Math.abs(a.y - b.y)).toBeLessThan(2);
  expect(Math.abs(a.x - b.x)).toBeGreaterThan(a.width);
  await shot(page, "mobile-light-graph");
  await page.locator(".react-flow__controls-zoomin").click();
  await page.waitForTimeout(300);
  const view = page.locator(".react-flow__viewport");
  const before = await view.getAttribute("style");
  server.jobs[ID] = job({
    steps: [
      ...steps(),
      {
        ...steps()[5],
        id: "fix1",
        kind: "fix",
        label: "Correction du test",
        depends: ["test1"],
      },
    ],
  });
  await expect(page.locator(".react-flow__node")).toHaveCount(8);
  await expect(page.locator(".react-flow__edge")).toHaveCount(8);
  expect(await view.getAttribute("style")).toBe(before);
  await page.getByText("Dernière étape").click();
  await page.waitForTimeout(500);
  await page.locator('.react-flow__node[data-id="test1"]').click();
  const detail = page.locator(".nodeSheet");
  await expect(detail).toContainText("npm test -- cart");
  await expect(detail).toContainText("run-42");
  await expect(detail).toContainText("Modification de src/cart/total.ts");
  await shot(page, "mobile-light-graph-detail");
  await page.keyboard.press("Escape");
  await expect(detail).toBeHidden();
  await expect(page.locator(".react-flow")).toBeVisible();
});

test("[API simulée] rechargement et coupure réseau en pleine mission", async ({
  page,
}) => {
  const server = await mock(page, {
    jobs: { [ID]: job({ phase: "running" }) },
  });
  await page.goto("/?job=" + ID);
  await expect(page.locator(".phase")).toContainText("Écriture du code");
  server.jobs[ID] = job({ phase: "fixing" });
  await page.reload();
  await expect(page.locator(".phase")).toContainText("Correction après tests");
  server.down = true;
  await expect(page.locator(".badge")).toHaveText("Reconnexion…");
  await expect(page.locator(".phase")).toContainText(
    "La mission continue sur le serveur",
  );
  server.jobs[ID] = review();
  server.down = false;
  await expect(page.getByText("Approuver et ouvrir une PR")).toBeVisible({
    timeout: 15000,
  });
  await expect(page.locator(".badge")).toHaveCount(0);
});

test("[API simulée] dépôt parmi 98, branches, explorateur sans mission", async ({
  page,
}) => {
  await mock(page);
  await page.goto("/");
  await page.getByLabel("Dépôt : " + REPO).click();
  await expect(page.locator(".options li")).toHaveCount(98);
  await shot(page, "mobile-light-repos");
  await page.getByLabel("Rechercher un dépôt").fill("projet-42");
  await page.locator(".options button").click();
  await page.getByLabel("Branche : main").click();
  await page.getByRole("button", { name: "feat/paiement" }).click();
  await expect(page.getByLabel("Branche : feat/paiement")).toBeVisible();
  await page.getByLabel("Explorer les fichiers").click();
  await page.getByRole("button", { name: "src", exact: true }).click();
  await page.getByRole("button", { name: "cart", exact: true }).click();
  await shot(page, "mobile-light-files");
  await page.getByRole("button", { name: "total.ts", exact: true }).click();
  await expect(page.locator(".plainCode")).toContainText(
    'contenu = "src/cart/total.ts"',
  );
  await fits(page);
  await page.getByLabel("Retour aux fichiers").click();
  await page.getByLabel("Filtrer par nom").fill("index");
  await expect(page.locator(".tree button")).toHaveCount(1);
});

test("[API simulée] terminal : séquences retirées, ajouts sans recréation", async ({
  page,
}) => {
  const server = await mock(page, { jobs: { [ID]: job() } });
  await page.goto("/?job=" + ID);
  await page.getByLabel("Diff, fichiers, graphe et terminal").click();
  await page.getByRole("tab", { name: "Terminal" }).click();
  await expect(page.locator(".xterm-rows")).toContainText("Clonage terminé");
  await page.locator(".xterm").evaluate((n) => (n.dataset.same = "yes"));
  const next = job();
  next.events = [
    ...server.jobs[ID].events,
    [Math.floor(Date.now() / 1000), "Tests relancés"],
  ];
  server.jobs[ID] = next;
  await expect(page.locator(".xterm-rows")).toContainText("Tests relancés");
  await expect(page.locator(".xterm")).toHaveAttribute("data-same", "yes");
  const text = await page.locator(".xterm-rows").innerText();
  expect(text.match(/Clonage terminé/g)).toHaveLength(1);
  await shot(page, "mobile-light-terminal");
});

test("[API simulée] paramètres : thème, quota, intégrations, révocation", async ({
  page,
}) => {
  const server = await mock(page);
  await page.goto("/");
  await page.getByLabel("Menu").click();
  await page.getByRole("button", { name: /Paramètres/ }).click();
  const sheet = page.getByRole("dialog").filter({ hasText: "Apparence" });
  await expect(sheet.locator('[data-integration="github"]')).toContainText(
    "Droits insuffisants",
  );
  await expect(sheet).toContainText("Bac à sable Docker");
  await shot(page, "mobile-light-settings");
  await sheet.getByRole("button", { name: "Sombre" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await sheet.getByLabel("Révoquer " + REPO).click();
  await page
    .getByRole("button", { name: "Révoquer", exact: true })
    .last()
    .click();
  await expect(sheet).toContainText("Aucun dépôt partagé");
  expect(server.calls).toEqual([["/consent", { repo: REPO, share: false }]]);
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

for (const width of [320, 375, 390, 430])
  test(`[API simulée] aucun débordement et cibles de 44 px à ${width} px`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 700 });
    const long =
      "Voir https://exemple.fr/" +
      "a".repeat(180) +
      "\n\n| Colonne | " +
      "Très longue | ".repeat(6) +
      "\n|---|" +
      "---|".repeat(6) +
      "\n| a | " +
      "b | ".repeat(6);
    await mock(page, {
      jobs: {
        [ID]: review({
          answer: long,
          prompt: "p".repeat(220),
          url: "https://github.com/a/b/pull/1",
          state: "pr_open",
          head: "kodo/" + "x".repeat(60),
          sha: "abc12345",
        }),
      },
    });
    await page.goto("/");
    await expect(page.getByLabel("Branche : main")).toBeVisible();
    await fits(page);
    await page.goto("/?job=" + ID);
    await expect(page.locator(".prCard")).toBeVisible();
    await fits(page);
    const small = await page.evaluate(() =>
      [
        ...document.querySelectorAll(
          "header button, .composer button, .actions .btn, .filesCard button",
        ),
      ]
        .map((n) => [
          n.getAttribute("aria-label") || n.textContent,
          n.getBoundingClientRect(),
        ])
        .filter(([, r]) => r.height < 43.5 || r.width < 43.5)
        .map(([name, r]) => name + " " + r.width + "x" + r.height),
    );
    expect(small).toEqual([]);
    expect(
      await mission(page).evaluate((n) => getComputedStyle(n).fontSize),
    ).toBe("16px");
    if (width === 320) await shot(page, "mobile-320");
  });

for (const colorScheme of ["light", "dark"])
  test.describe(colorScheme, () => {
    test.use({ colorScheme });
    test(`[API simulée] thème ${colorScheme} : contraste AA et captures`, async ({
      page,
    }) => {
      const history = [
        {
          id: ID,
          state: "review",
          repo: REPO,
          branch: "main",
          prompt: review().prompt,
          updated: Date.now() / 1000 - 300,
        },
        {
          id: NEXT,
          state: "running",
          repo: REPO,
          branch: "main",
          prompt: "Traduire la page contact en anglais",
          updated: Date.now() / 1000 - 30,
        },
        {
          id: "c".repeat(32),
          state: "merged",
          repo: REPO,
          branch: "main",
          prompt: "Mettre à jour le pied de page",
          updated: Date.now() / 1000 - 190000,
        },
      ];
      await mock(page, {
        jobs: { [ID]: review(), [NEXT]: job({ id: NEXT }) },
        studio: studio({ history }),
      });
      await page.goto("/");
      await expect(page.locator("html")).toHaveAttribute(
        "data-theme",
        colorScheme,
      );
      const ratios = await page.evaluate(() => {
        const css = getComputedStyle(document.documentElement);
        const lum = (name) => {
          const [r, g, b] = css
            .getPropertyValue(name)
            .trim()
            .slice(1)
            .match(/../g)
            .map((h) => parseInt(h, 16) / 255)
            .map((v) =>
              v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4,
            );
          return 0.2126 * r + 0.7152 * g + 0.0722 * b;
        };
        const pairs = [["--accent-ink", "--accent"]];
        for (const text of [
          "--ink",
          "--muted",
          "--dim",
          "--accent-text",
          "--ok",
          "--bad",
        ])
          for (const back of ["--bg", "--side-bg", "--surface", "--raised"])
            pairs.push([text, back]);
        for (const text of ["--ink", "--muted", "--dim"])
          pairs.push([text, "--hover"]);
        return pairs.map(([a, b]) => {
          const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
          return [a + " / " + b, (hi + 0.05) / (lo + 0.05)];
        });
      });
      expect(ratios.filter(([, r]) => r < 4.5)).toEqual([]);
      await page.waitForTimeout(400);
      await shot(page, `mobile-${colorScheme}-home-history`);
      await page.goto("/?job=" + ID);
      await expect(page.locator(".filesCard")).toBeVisible();
      await shot(page, `mobile-${colorScheme}-review-2`);
      await page.goto("/?job=" + NEXT);
      await expect(page.locator(".phase")).toBeVisible();
      await shot(page, `mobile-${colorScheme}-running-2`);
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/");
      await expect(page.getByLabel("Branche : main")).toBeVisible();
      await shot(page, `desktop-${colorScheme}-home`);
      await page.goto("/?job=" + ID);
      await page.getByText("Voir le diff").click();
      await expect(page.locator(".dl.add").first()).toBeVisible();
      await shot(page, `desktop-${colorScheme}-review-diff`);
      await page.getByRole("tab", { name: "Graphe" }).click();
      await expect(page.locator(".react-flow__node")).toHaveCount(7);
      await shot(page, `desktop-${colorScheme}-graph`);
      await page.getByRole("tab", { name: "Fichiers" }).click();
      await page
        .getByRole("button", { name: /acme|boutique/ })
        .last()
        .click();
      await page.getByRole("button", { name: "src", exact: true }).click();
      await page.getByRole("button", { name: "money.ts", exact: true }).click();
      await expect(page.locator(".monaco-editor .view-lines")).toContainText(
        "contenu",
      );
      await shot(page, `desktop-${colorScheme}-code`);
      await fits(page);
    });
  });

test("[API simulée] ordinateur : Entrée envoie, aucune erreur CSP", async ({
  page,
}) => {
  const problems = [];
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  page.on("pageerror", (e) => problems.push(String(e)));
  await page.setViewportSize({ width: 1440, height: 900 });
  await mock(page, {
    jobs: {
      [ID]: review({
        prompt: "Bonjour Kodo",
        preview:
          "<style>h1{color:red}</style><h1>Aperçu réel</h1><script>document.body.innerHTML='non'</script>",
      }),
    },
  });
  await page.goto("/");
  await expect(page.getByLabel("Branche : main")).toBeVisible();
  await mission(page).fill("Bonjour Kodo");
  await mission(page).press("Enter");
  await expect(page.locator("h2.bubble")).toHaveText("Bonjour Kodo");
  await page.getByText("Voir le diff").click();
  expect(await page.locator(".dl code").allInnerTexts()).toContain(
    DIFF.split("\n")[7],
  );
  await page.getByRole("tab", { name: "Aperçu" }).click();
  await expect(page.frameLocator("iframe").getByRole("heading")).toHaveText(
    "Aperçu réel",
  );
  await page.getByRole("tab", { name: "Fichiers" }).click();
  await page.locator(".tree").getByText("src/cart", { exact: true }).click();
  await page.locator(".tree").getByText("total.ts", { exact: true }).click();
  await expect(page.locator(".monaco-editor .view-lines")).toContainText(
    "contenu de la mission",
  );
  await page.waitForTimeout(500); // let the worker start
  // The sandboxed preview blocks its script: that report is expected.
  // WebKit reports the viewport key it does not know, then ignores it as intended.
  expect(
    problems.filter((p) => !/srcdoc|sandbox|"interactive-widget"/i.test(p)),
  ).toEqual([]);
});

test.describe("petit téléphone", () => {
  test.use({ viewport: { width: 320, height: 568 } });
  test("[API simulée] connexion visible sans défiler, diagnostic replié", async ({
    page,
  }) => {
    const auth = { url: "http://localhost:1", anon_key: "x" };
    await mock(page, { status: { demo: false, auth } });
    await page.goto("/");
    const send = page.getByRole("button", { name: "Se connecter" });
    await expect(send).toBeInViewport({ ratio: 1 });
    await expect(page.getByLabel("Mot de passe")).toBeInViewport({ ratio: 1 });
    await expect(page.locator('[data-check="database"]')).toBeHidden();
    await page.getByText("Services opérationnels").click();
    await expect(page.locator('[data-check="database"]')).toBeVisible();
    await fits(page);
  });
});
test("[API simulée] service en panne : diagnostic ouvert", async ({ page }) => {
  await mock(page, { status: { demo: false, ready: false } });
  await page.goto("/");
  await expect(page.getByText("Un service ne répond pas")).toBeVisible();
  await expect(page.locator('[data-check="database"]')).toBeVisible();
});

test("[API simulée] conflit : mise à jour proposée, fichiers bien qualifiés", async ({
  page,
}) => {
  const diff = `diff --git a/new.ts b/new.ts
new file mode 100644
--- /dev/null
+++ b/new.ts
@@ -0,0 +1 @@
+const role = "user\u202e";
diff --git a/old.ts b/old.ts
deleted file mode 100644
--- a/old.ts
+++ /dev/null
@@ -1 +0,0 @@
-const old = 1;
`;
  const over = { state: "review", conflict: true, diff, files: undefined };
  const server = await mock(page, { jobs: { [ID]: job(over) } });
  await page.goto("/?job=" + ID);
  await expect(page.getByText("Approuver et ouvrir une PR")).toHaveCount(0);
  await page.getByRole("button", { name: "Mettre à jour" }).click();
  await expect
    .poll(() => server.calls.map((c) => c[0]))
    .toContain(`/jobs/${ID}/rebase`);
  await page.getByText("Voir le diff").click();
  await expect(page.locator(".dl code").nth(1)).toContainText("⟦U+202E⟧");
  await expect(page.getByText("Supprimé").first()).toBeAttached();
  await expect(page.getByText("Ajouté").first()).toBeAttached();
});

test("[API simulée] réessayer sans autorisation ouvre l’accord puis relance", async ({
  page,
}) => {
  const failed = job({
    state: "failed",
    error:
      "Lecture du dépôt par Gemini non autorisée. Autorisez-la, puis relancez.",
  });
  const server = await mock(page, {
    studio: studio({}, false),
    jobs: { [ID]: failed },
    post: (path, body, s) =>
      path.endsWith("/retry") && !Object.values(s.studio.projects)[0].shared
        ? { status: 412, body: { detail: "Autorisez d’abord Gemini" } }
        : undefined,
  });
  await page.goto("/?job=" + ID);
  await page.getByRole("button", { name: "Réessayer" }).click();
  await page.getByText("Autoriser ce dépôt").click();
  await expect
    .poll(() => server.calls.map((c) => c[0]))
    .toEqual([`/jobs/${ID}/retry`, "/consent", `/jobs/${ID}/retry`]);
});

const told = () => [
  {
    ...steps()[0],
    id: "m1",
    kind: "model",
    label: "Gemini",
    status: "completed",
    duration: 900,
    text: "Je commence par lire le calcul du total.",
  },
  ...steps()
    .slice(0, 4)
    .map((s) => ({ ...s, status: "completed", duration: 80 })),
  {
    ...steps()[0],
    id: "u1",
    kind: "message",
    label: "Pense aussi aux paniers vides",
    status: "completed",
  },
  {
    ...steps()[0],
    id: "m2",
    kind: "model",
    label: "Gemini",
    status: "completed",
    duration: 900,
    text: "La remise n’est pas bornée. Je corrige `total()`.",
  },
  {
    ...steps()[0],
    id: "e1",
    kind: "edit",
    label: "Modification de src/cart/total.ts",
    files: ["src/cart/total.ts"],
    status: "completed",
    duration: 40,
    additions: 2,
    deletions: 1,
    patch: DIFF.split("\n").slice(2, 11).join("\n"),
  },
];
test.describe("fil de travail", () => {
  test.use({ colorScheme: "dark" });
  test("[API simulée] on écrit à Kodo pendant qu’il travaille", async ({
    page,
  }) => {
    const server = await mock(page, {
      jobs: { [ID]: job({ steps: told(), plan: [], phase: "running" }) },
      post: (path, body, s) => {
        if (!path.endsWith("/message")) return;
        const step = {
          ...told()[5],
          id: "u2",
          label: body.text,
          status: "queued",
        };
        s.jobs[ID] = job({ steps: [...told(), step], plan: [] });
        return { body: { id: ID } };
      },
    });
    await page.goto("/?job=" + ID);
    await expect(page.getByText("Je commence par lire")).toBeVisible();
    await expect(page.locator(".editCard")).toContainText("Math.max(0");
    await expect(page.locator(".fold")).toContainText("lecture");
    await expect(page.getByLabel("Arrêter la mission")).toBeEnabled();
    await mission(page).fill("Et ajoute un test");
    await page.getByLabel("Envoyer à Kodo").click();
    await expect(page.getByText("Lu à la prochaine étape")).toBeVisible();
    await expect(page.getByLabel("Arrêter la mission")).toBeEnabled();
    await expect(mission(page)).toHaveValue("");
    expect(server.calls).toEqual([
      [`/jobs/${ID}/message`, { text: "Et ajoute un test" }],
    ]);
    await fits(page);
    await shot(page, "mobile-dark-steer");
  });
});

test("[API simulée] un message arrivé trop tard devient la suite", async ({
  page,
}) => {
  const server = await mock(page, {
    jobs: { [ID]: job() },
    post: (path, _, s) => {
      if (path.endsWith("/message"))
        return { status: 409, body: { detail: "La mission est terminée" } };
      s.jobs[NEXT] = job({ id: NEXT, prompt: "Et ajoute un test" });
      return { body: { id: NEXT } };
    },
  });
  await page.goto("/?job=" + ID);
  await expect(page.locator(".phase")).toBeVisible();
  await mission(page).fill("Et ajoute un test");
  await page.getByLabel("Envoyer à Kodo").click();
  await expect(page).toHaveURL(new RegExp("job=" + NEXT));
  expect(server.calls[1][0]).toBe("/jobs");
  expect(server.calls[1][1].parent).toBe(ID);
});
