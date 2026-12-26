import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "tests/e2e",
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    headless: true,
    locale: "zh-TW",
    channel: process.env.PW_CHANNEL, // 例如 PW_CHANNEL=chrome，改用電腦上已安裝的 Chrome
    trace: "retain-on-failure", // 失敗時可以逐步重播
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "電腦", use: { ...devices["Desktop Chrome"] } },
    { name: "手機", use: { ...devices["Pixel 7"] } },
  ],
});
