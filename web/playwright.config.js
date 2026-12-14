export default {
  use: {
    baseURL: "http://localhost:3000",
    launchOptions: { executablePath: process.env.CHROMIUM },
  },
  testDir: "./e2e",
  timeout: 20000,
};
