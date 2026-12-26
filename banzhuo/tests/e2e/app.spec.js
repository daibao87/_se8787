// e2e 測試：用無頭瀏覽器像真人一樣操作網頁。元素用畫面上看得到的文字尋找，不依賴 CSS class。
import { test as base, expect } from "@playwright/test";
import { startServer } from "../server.js";

// 每個 worker 各自啟動一個伺服器，測試可以同時進行
const test = base.extend({
  server: [
    async ({}, use) => {
      const server = await startServer();
      await use(server);
      await server.stop();
    },
    { scope: "worker" },
  ],
  baseURL: async ({ server }, use) => use(server.url),
  // 任何測試只要出現沒有處理的程式錯誤就算失敗
  page: async ({ page }, use) => {
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await use(page);
    expect(errors).toEqual([]);
  },
});

async function openTable(page, name, members) {
  await page.goto("/");
  await page.getByLabel("這一桌叫什麼").fill(name);
  for (const [i, member] of members.entries()) {
    const input = page.getByLabel(`第 ${i + 1} 個人的名字`);
    if (!(await input.isVisible())) await page.getByRole("button", { name: "多一個人" }).click();
    await input.fill(member);
  }
  await page.getByRole("button", { name: "開桌" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(name);
}

async function addExpense(page, { title, amount, payer, without = [] }) {
  await page.getByLabel("項目").fill(title);
  await page.getByLabel("金額").fill(String(amount));
  await page.getByLabel("誰先付的").selectOption(payer);
  for (const name of without) await page.getByLabel(`${name}要分攤`).uncheck();
  await page.getByRole("button", { name: "記下來" }).click();
  await expect(page.getByRole("list", { name: "帳目" })).toContainText(title);
}

const transfers = (page) => page.getByRole("list", { name: "還款清單" }).getByRole("listitem");

test("從開桌到結清的完整流程", async ({ page }) => {
  await openTable(page, "週五海產店", ["小明", "小華", "小美", "阿德", "阿芳"]);
  await expect(page.getByText("還沒有帳")).toBeVisible();

  await addExpense(page, { title: "合菜", amount: 5000, payer: "小明" });
  await expect(transfers(page)).toHaveCount(4);
  await addExpense(page, { title: "啤酒", amount: 600, payer: "小華", without: ["小美", "阿芳"] });
  // 小明 +4000-200、小華 -1000+400、小美 -1000、阿德 -1200、阿芳 -1000
  await expect(transfers(page).filter({ hasText: "小華 給 小明 600 元" })).toBeVisible();
  await expect(transfers(page).filter({ hasText: "阿德 給 小明 1,200 元" })).toBeVisible();

  for (let left = 4; left > 0; left -= 1) {
    await expect(transfers(page)).toHaveCount(left);
    await transfers(page).first().getByRole("button", { name: "已付清" }).click();
  }
  await expect(page.getByText("都結清了")).toBeVisible();
});

test("依份數分攤", async ({ page }) => {
  await openTable(page, "KTV", ["小明", "小華"]);
  await page.getByLabel("金額").fill("900");
  await page.getByLabel("小華的份數").fill("2");
  await expect(page.getByText("共 3 份，每份約 300 元")).toBeVisible();
  await addExpense(page, { title: "包廂", amount: 900, payer: "小明" });
  await expect(transfers(page)).toHaveText(/小華 給 小明 600 元/);
});

test("朋友打開同一個網址能看到帳，也能一起記", async ({ page, browser }) => {
  await openTable(page, "露營", ["小明", "小華"]);
  await addExpense(page, { title: "食材", amount: 800, payer: "小明" });

  const friend = await (await browser.newContext()).newPage();
  await friend.goto(page.url());
  await expect(transfers(friend)).toHaveText(/小華 給 小明 400 元/);
  await addExpense(friend, { title: "木炭", amount: 200, payer: "小華" });

  await page.reload();
  await expect(transfers(page)).toHaveText(/小華 給 小明 300 元/);
  await friend.context().close();
});

test("刪除帳目前會確認，取消就不刪", async ({ page }) => {
  await openTable(page, "早午餐", ["小明", "小華"]);
  await addExpense(page, { title: "鬆餅", amount: 500, payer: "小明" });

  page.once("dialog", (dialog) => dialog.dismiss());
  await page.getByRole("button", { name: "刪除鬆餅" }).click();
  await expect(page.getByRole("list", { name: "帳目" })).toContainText("鬆餅");

  page.once("dialog", (dialog) => {
    expect(dialog.message()).toContain("鬆餅");
    dialog.accept();
  });
  await page.getByRole("button", { name: "刪除鬆餅" }).click();
  await expect(page.getByText("還沒有帳")).toBeVisible();
});

test("晚到的朋友可以加入", async ({ page }) => {
  await openTable(page, "火鍋", ["小明", "小華"]);
  await page.getByLabel("晚到的朋友").fill("阿德");
  await page.getByRole("button", { name: "加入" }).click();
  await expect(page.getByLabel("阿德要分攤")).toBeChecked();
});

test("輸入有問題時顯示原因，並保留已填的內容", async ({ page }) => {
  await page.goto("/");
  await page.getByLabel("這一桌叫什麼").fill("聚餐");
  await page.getByLabel("第 1 個人的名字").fill("小明");
  await page.getByLabel("第 2 個人的名字").fill("小明");
  await page.getByRole("button", { name: "開桌" }).click();
  await expect(page.getByRole("alert")).toContainText("名字「小明」重複了");
  await expect(page.getByLabel("這一桌叫什麼")).toHaveValue("聚餐");
});

test("斷線時提示使用者，恢復後可以直接重送", async ({ page }) => {
  await openTable(page, "夜市", ["小明", "小華"]);
  await page.route("**/expenses", (route) => route.abort());
  await page.getByLabel("項目").fill("蚵仔煎");
  await page.getByLabel("金額").fill("160");
  await page.getByRole("button", { name: "記下來" }).click();
  await expect(page.getByRole("alert")).toContainText("連不上伺服器");
  await expect(page.getByLabel("項目")).toHaveValue("蚵仔煎");

  await page.unroute("**/expenses");
  await page.getByRole("button", { name: "記下來" }).click();
  await expect(page.getByRole("list", { name: "帳目" })).toContainText("蚵仔煎");
  await expect(page.getByRole("alert")).toBeHidden();
});

test("連點按鈕只會記一筆", async ({ page }) => {
  await openTable(page, "熱炒", ["小明", "小華"]);
  await page.route("**/expenses", async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 300)); // 模擬網路很慢
    await route.continue();
  });
  await page.getByLabel("項目").fill("炒麵");
  await page.getByLabel("金額").fill("120");
  await page.getByRole("button", { name: "記下來" }).dblclick();
  const entries = page.getByRole("list", { name: "帳目" }).getByRole("listitem");
  await expect(entries).toHaveCount(1);
  await page.reload();
  await expect(entries).toHaveCount(1);
});

test("名字裡的 HTML 只會顯示成文字", async ({ page }) => {
  const nasty = "<img src=x>";
  await openTable(page, "資安課", [nasty, "小華"]);
  await expect(page.getByLabel(`${nasty}要分攤`)).toBeVisible();
  await expect(page.locator("main img")).toHaveCount(0);
});

test("網址錯誤時說明原因並能回首頁", async ({ page }) => {
  await page.goto("/t/00000000000000000000000000000000");
  await expect(page.getByText("找不到這一桌")).toBeVisible();
  await page.getByRole("link", { name: "回首頁開新的一桌" }).click();
  await expect(page.getByRole("button", { name: "開桌" })).toBeVisible();
});

test("首頁列出最近的桌", async ({ page }) => {
  await openTable(page, "尾牙", ["小明", "小華"]);
  await page.goto("/");
  await page.getByRole("link", { name: "尾牙" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("尾牙");
});

test("畫面不會超出螢幕寬度", async ({ page }) => {
  await openTable(page, "名稱很長的一桌".repeat(5), ["名字非常非常長的朋友", "小華", "小美", "阿德"]);
  await addExpense(page, { title: "很長的項目名稱".repeat(5), amount: 10000000, payer: "小華" });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});
