import { existsSync } from "node:fs";
import { devices } from "@playwright/test";
// CHROMIUM points to an installed browser; otherwise Playwright's own is used.
const installed = "/opt/pw-browsers/chromium";
const executablePath =
  process.env.CHROMIUM || (existsSync(installed) ? installed : undefined);
const baseURL = process.env.KODO_WEB_URL || "http://localhost:3000";
const chromium = { browserName: "chromium", launchOptions: { executablePath } };

// The interface alone: every /api/* call is mocked in the browser.
const ui = (name, use) => ({
  name,
  testMatch: "ui.spec.js",
  use: { ...use, serviceWorkers: "block" },
});
export default {
  testDir: "./e2e",
  timeout: 30000,
  use: { baseURL },
  projects: [
    ui("ui", chromium),
    // Needs `npx playwright install firefox webkit`, as done in CI.
    ...(process.env.CI
      ? [
          ui("ui-firefox", devices["Desktop Firefox"]),
          ui("ui-webkit", devices["Desktop Safari"]),
        ]
      : []),
    // The real demo stack (demo.sh): API, worker and local Git, on Chromium.
    { name: "demo", testMatch: "studio.spec.js", use: chromium },
  ],
  // Serve the last build unless something (demo.sh, another URL) already runs.
  webServer: process.env.KODO_WEB_URL
    ? undefined
    : { command: "npm run start", url: baseURL, reuseExistingServer: true },
};
