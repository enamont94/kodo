// Realistic API payloads for the interface tests. Nothing here reaches the app.
export const ID = "a".repeat(32);
export const NEXT = "b".repeat(32);
export const REPO = "acme/boutique-en-ligne";
const now = () => Date.now();
const step = (id, kind, label, extra = {}) => ({
  id,
  kind,
  label,
  status: "completed",
  start: now() - 60000,
  at: now() - 58000,
  duration: 1240,
  depends: [],
  ...extra,
});
export const steps = () => [
  step("queue", "queue", "Mission reçue", { duration: 310 }),
  step("clone", "git", "Clonage de main", { depends: ["queue"] }),
  step("read1", "read", "Lecture de src/cart/total.ts", {
    depends: ["clone"],
    files: ["src/cart/total.ts"],
    output: "export function total(items) {",
  }),
  step("search1", "search", "Recherche « applyDiscount »", {
    depends: ["clone"],
    input: "applyDiscount",
    output: "src/cart/total.ts:12\nsrc/cart/total.test.ts:4",
  }),
  step("model1", "model", "Gemini prépare la correction", {
    depends: ["read1", "search1"],
    duration: 8420,
  }),
  step("edit1", "edit", "Modification de src/cart/total.ts", {
    depends: ["model1"],
    files: ["src/cart/total.ts"],
  }),
  step("test1", "test", "npm test", {
    depends: ["edit1"],
    input: "npm test -- cart",
    status: "running",
    duration: undefined,
    start: now() - 4000,
    at: now() - 4000,
    run_id: "run-42",
  }),
];
export const DIFF = `diff --git a/src/cart/total.ts b/src/cart/total.ts
index 1111111..2222222 100644
--- a/src/cart/total.ts
+++ b/src/cart/total.ts
@@ -10,5 +10,6 @@ import { round } from "../money";
 export function total(items: Item[], discount = 0) {
   const sum = items.reduce((n, i) => n + i.price * i.quantity, 0);
-  return sum - discount;
+  // Une remise ne peut pas rendre le total négatif, même si elle dépasse le montant du panier complet.
+  return round(Math.max(0, sum - discount));
 }
diff --git a/src/cart/total.test.ts b/src/cart/total.test.ts
new file mode 100644
--- /dev/null
+++ b/src/cart/total.test.ts
@@ -0,0 +1,3 @@
+import { total } from "./total";
+test("remise supérieure au panier", () => {
+  expect(total([{ price: 5, quantity: 1 }], 9)).toBe(0); });
`;
export const FILES = [
  { path: "src/cart/total.ts", status: "modified", additions: 2, deletions: 1 },
  {
    path: "src/cart/total.test.ts",
    status: "added",
    additions: 3,
    deletions: 0,
  },
];
export const job = (over = {}) => ({
  id: ID,
  repo: REPO,
  branch: "main",
  prompt:
    "Le total du panier devient négatif quand la remise dépasse le montant.",
  state: "running",
  phase: "testing",
  plan: [
    { text: "Lire le calcul du total", done: true },
    { text: "Borner la remise au montant du panier", done: true },
    { text: "Ajouter un test pour ce cas", done: false },
  ],
  steps: steps(),
  events: [
    [Math.floor(now() / 1000) - 60, "Mission reçue"],
    [Math.floor(now() / 1000) - 50, "\u001b[31mClonage\u001b[0m terminé"],
  ],
  thread: [],
  ...over,
});
export const review = (over = {}) =>
  job({
    state: "review",
    phase: undefined,
    steps: steps().map((s) => ({
      ...s,
      status: "completed",
      duration: s.duration || 5300,
    })),
    answer:
      "Le total ne peut plus devenir négatif.\n\n- `total()` borne la remise au montant du panier\n- un test couvre une remise supérieure au panier",
    diff: DIFF,
    files: FILES,
    tests: {
      status: "not_run",
      detail: "Ce serveur ne peut pas exécuter les commandes du dépôt.",
    },
    provider: "Gemini",
    calls: 6,
    tokens: 12840,
    base: "9".repeat(40),
    ...over,
  });
export function studio(over = {}, shared = true) {
  const projects = {
    [REPO]: {
      branches: [],
      shared,
      can_run: true,
      merge: true,
      auto: false,
      connections: [],
      context: {},
      models: ["gemini"],
    },
  };
  for (let n = 1; n < 98; n++)
    projects["acme/projet-" + String(n).padStart(2, "0")] = {
      ...projects[REPO],
      shared: false,
      can_run: false,
    };
  return {
    demo: false,
    push: "",
    subscribed: false,
    semantic: false,
    free: true,
    remaining: 27,
    quota: { used: 62, limit: 250 },
    runtime: {
      mode: "docker",
      executes: true,
      detail: "Commandes isolées, sans accès réseau.",
    },
    github_app: "",
    projects,
    history: [],
    ...over,
  };
}
const status = {
  service: "app",
  demo: true, // skips Supabase; /studio decides everything else
  environment: "test",
  ready: true,
  auth: null,
  checks: [
    {
      id: "database",
      label: "Base de données",
      ok: true,
      detail: "Joignable",
      where: "app",
      required: true,
    },
  ],
};
/** Mock the whole API. The returned object can be changed during a test. */
export async function mock(page, initial = {}) {
  const server = {
    studio: studio(),
    jobs: {},
    calls: [],
    down: false,
    post: () => undefined,
    ...initial,
  };
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname.replace("/api", "");
    const reply = (body, code = 200) =>
      route.fulfill({ status: code, json: body });
    if (server.down) return route.abort();
    if (route.request().method() === "POST") {
      const body = route.request().postDataJSON();
      server.calls.push([path, body]);
      const custom = server.post(path, body, server);
      if (custom) return reply(custom.body, custom.status || 200);
      if (path === "/consent") {
        server.studio.projects[body.repo].shared = body.share;
        return reply({ ok: true });
      }
      if (path === "/jobs") {
        server.jobs[ID] ||= job({ prompt: body.prompt });
        return reply({ id: ID });
      }
      return reply({ id: path.split("/")[2] });
    }
    if (path === "/status") return reply({ ...status, ...server.status });
    if (path === "/studio") return reply(server.studio);
    if (path === "/integrations")
      return reply({
        items: [
          {
            id: "gemini",
            label: "Gemini",
            state: "CONNECTED",
            detail: "Offre gratuite",
            checked: Math.floor(now() / 1000) - 120,
          },
          {
            id: "github",
            label: "GitHub App",
            state: "INSUFFICIENT_PERMISSIONS",
            detail: "Lecture seule : l’écriture des PR manque.",
            checked: Math.floor(now() / 1000) - 120,
          },
          {
            id: "vercel",
            label: "Vercel",
            state: "DISCONNECTED",
            detail: "Aucun jeton configuré.",
            checked: 0,
          },
        ],
      });
    if (path === "/repos/branches")
      return reply({ branches: ["develop", "main", "feat/paiement"] });
    if (path === "/repos/tree")
      return reply({
        files: [
          "README.md",
          "package.json",
          "src/cart/total.ts",
          "src/cart/cart.tsx",
          "src/money.ts",
          "apps/web/src/index.html",
        ],
        truncated: false,
      });
    if (path === "/repos/file")
      return reply({
        content:
          'export const contenu = "' +
          url.searchParams.get("path") +
          '";\n// ' +
          "x".repeat(200),
      });
    const [, , id, kind] = path.split("/");
    const found = server.jobs[id];
    if (!found) return reply({ detail: "Mission introuvable" }, 404);
    if (kind === "events")
      return route.fulfill({
        contentType: "text/event-stream",
        body: "data: " + JSON.stringify(found) + "\n\n",
      });
    if (kind === "files")
      return reply(
        url.searchParams.get("path")
          ? { content: "// contenu de la mission\n" }
          : { files: FILES.map((f) => f.path) },
      );
    return reply(found);
  });
  return server;
}
