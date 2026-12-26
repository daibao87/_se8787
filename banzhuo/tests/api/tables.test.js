// 系統測試：啟動真正的伺服器，只透過 HTTP 操作，不碰內部程式。
import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { after, before, test } from "node:test";
import { startServer } from "../server.js";

let server;
before(async () => (server = await startServer()));
after(() => server.stop());

async function api(method, path, body, base = server.url) {
  const response = await fetch(`${base}/api${path}`, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
  return { status: response.status, headers: response.headers, data: await response.json() };
}

async function open(members = ["小明", "小華", "小美"]) {
  const { data } = await api("POST", "/tables", { name: "週五海產店", members });
  return { id: data.id, ids: data.members.map((member) => member.id) };
}
const everyone = (ids) => Object.fromEntries(ids.map((id) => [id, 1]));
const balances = (data) => data.members.map((member) => member.balance);

test("健康檢查", async () => {
  const { status, data } = await api("GET", "/health");
  assert.equal(status, 200);
  assert.deepEqual(data, { ok: true });
});

test("開桌後可以用網址讀回相同的內容", async () => {
  const created = await api("POST", "/tables", { name: " 週五海產店 ", members: ["小明", "小華"] });
  assert.equal(created.status, 201);
  assert.match(created.data.id, /^[0-9a-f]{32}$/);
  assert.equal(created.data.name, "週五海產店");
  const read = await api("GET", `/tables/${created.data.id}`);
  assert.equal(read.status, 200);
  assert.deepEqual(read.data, created.data);
});

test("完整流程：記帳、還款、結清", async () => {
  const { id, ids } = await open();
  const [ming, hua, mei] = ids;

  let result = await api("POST", `/tables/${id}/expenses`, { title: "合菜", amount: 3000, payer: ming, weights: everyone(ids) });
  assert.equal(result.status, 201);
  assert.deepEqual(balances(result.data), [2000, -1000, -1000]);

  result = await api("POST", `/tables/${id}/expenses`, { title: "飲料", amount: 300, payer: hua, weights: { [hua]: 1, [mei]: 2 } });
  assert.deepEqual(result.data.entries[0].shares, [{ member: hua, amount: 100 }, { member: mei, amount: 200 }]);
  assert.deepEqual(balances(result.data), [2000, -800, -1200]);
  assert.equal(result.data.total, 3300);

  for (const transfer of result.data.transfers) {
    result = await api("POST", `/tables/${id}/payments`, transfer);
    assert.equal(result.status, 201);
  }
  assert.deepEqual(balances(result.data), [0, 0, 0]);
  assert.deepEqual(result.data.transfers, []);
  assert.equal(result.data.total, 3300);
});

test("除不盡時加總仍等於總額", async () => {
  const { id, ids } = await open();
  const { data } = await api("POST", `/tables/${id}/expenses`, { title: "冰", amount: 100, payer: ids[0], weights: everyone(ids) });
  const shares = data.entries[0].shares.map((share) => share.amount);
  assert.equal(shares.reduce((a, b) => a + b), 100);
  assert.deepEqual(shares.toSorted(), [33, 33, 34]);
});

test("中途加入的人不用分攤之前的帳", async () => {
  const { id, ids } = await open(["小明", "小華"]);
  await api("POST", `/tables/${id}/expenses`, { title: "合菜", amount: 1000, payer: ids[0], weights: everyone(ids) });
  const { status, data } = await api("POST", `/tables/${id}/members`, { name: "阿德" });
  assert.equal(status, 201);
  assert.deepEqual(balances(data), [500, -500, 0]);
  const again = await api("POST", `/tables/${id}/members`, { name: "阿德" });
  assert.equal(again.status, 422);
  assert.match(again.data.error, /重複/);
});

test("刪除帳目後餘額還原，重複刪除回 404", async () => {
  const { id, ids } = await open();
  const added = await api("POST", `/tables/${id}/expenses`, { title: "合菜", amount: 900, payer: ids[0], weights: everyone(ids) });
  const path = `/tables/${id}/entries/${added.data.entries[0].id}`;
  const removed = await api("DELETE", path);
  assert.equal(removed.status, 200);
  assert.deepEqual(balances(removed.data), [0, 0, 0]);
  assert.equal((await api("DELETE", path)).status, 404);
});

test("同一筆還款同時送出多次，只會成功一次", async () => {
  const { id, ids } = await open(["小明", "小華"]);
  const { data } = await api("POST", `/tables/${id}/expenses`, { title: "合菜", amount: 1000, payer: ids[0], weights: everyone(ids) });
  const results = await Promise.all(Array.from({ length: 10 }, () => api("POST", `/tables/${id}/payments`, data.transfers[0])));
  assert.deepEqual(results.map((result) => result.status).toSorted(), [201, ...Array(9).fill(409)]);
  assert.deepEqual(balances((await api("GET", `/tables/${id}`)).data), [0, 0]);
});

test("多人同時記帳，不會漏掉任何一筆", async () => {
  const { id, ids } = await open();
  await Promise.all(
    Array.from({ length: 30 }, (_, i) =>
      api("POST", `/tables/${id}/expenses`, { title: `第 ${i} 筆`, amount: 100, payer: ids[i % 3], weights: everyone(ids) }),
    ),
  );
  const { data } = await api("GET", `/tables/${id}`);
  assert.equal(data.entries.length, 30);
  assert.equal(data.total, 3000);
  assert.deepEqual(balances(data), [0, 0, 0]); // 每人各付 10 筆，零頭也輪流分攤
});

test("不能動到別桌的資料", async () => {
  const [mine, other] = [await open(), await open()];
  const added = await api("POST", `/tables/${other.id}/expenses`, { title: "合菜", amount: 900, payer: other.ids[0], weights: everyone(other.ids) });
  assert.equal((await api("DELETE", `/tables/${mine.id}/entries/${added.data.entries[0].id}`)).status, 404);
  const cross = await api("POST", `/tables/${mine.id}/expenses`, { title: "合菜", amount: 900, payer: other.ids[0], weights: everyone(mine.ids) });
  assert.equal(cross.status, 422);
  assert.equal((await api("GET", `/tables/${other.id}`)).data.entries.length, 1);
});

test("不合規則的輸入會被拒絕，而且說明原因", async (t) => {
  const { id, ids } = await open();
  const good = { title: "合菜", amount: 100, payer: ids[0], weights: everyone(ids) };
  const cases = [
    ["只有一個人", "/tables", { name: "桌", members: ["小明"] }, 422, /至少/],
    ["名字重複", "/tables", { name: "桌", members: ["小明", "小明 "] }, 422, /重複/],
    ["沒有桌名", "/tables", { name: "  ", members: ["小明", "小華"] }, 422, /請填寫/],
    ["金額是 0", `/tables/${id}/expenses`, { ...good, amount: 0 }, 422, /金額/],
    ["金額是負數", `/tables/${id}/expenses`, { ...good, amount: -100 }, 422, /金額/],
    ["金額太大", `/tables/${id}/expenses`, { ...good, amount: 10000001 }, 422, /金額/],
    ["金額有小數", `/tables/${id}/expenses`, { ...good, amount: 10.5 }, 422, /格式/],
    ["沒有人分攤", `/tables/${id}/expenses`, { ...good, weights: {} }, 422, /至少/],
    ["份數是 0", `/tables/${id}/expenses`, { ...good, weights: { [ids[0]]: 0 } }, 422, /份數/],
    ["缺少欄位", `/tables/${id}/expenses`, { title: "合菜" }, 422, /格式/],
    ["還款金額不對", `/tables/${id}/payments`, { from: ids[1], to: ids[0], amount: 5 }, 409, /更新/],
    ["不是 JSON", "/tables", "{oops", 400, /格式/],
    ["內容太大", "/tables", { name: "桌", members: ["a".repeat(20000)] }, 413, /太大/],
  ];
  for (const [name, path, body, status, message] of cases) {
    await t.test(name, async () => {
      const result = await api("POST", path, body);
      assert.equal(result.status, status);
      assert.match(result.data.error, message);
    });
  }
  assert.equal((await api("GET", `/tables/${id}`)).data.entries.length, 0);
});

test("找不到的資源回 404，錯誤的方法回 405", async () => {
  assert.equal((await api("GET", "/tables/00000000000000000000000000000000")).status, 404);
  assert.equal((await api("GET", "/nothing")).status, 404);
  assert.equal((await fetch(`${server.url}/api/tables`, { method: "PUT" })).status, 405);
});

test("特殊字元只當成一般文字", async () => {
  const nasty = "'); DROP TABLE tables;--";
  const { status, data } = await api("POST", "/tables", { name: nasty, members: ["<b>甲</b>", "乙"] });
  assert.equal(status, 201);
  assert.equal(data.name, nasty);
  assert.equal(data.members[0].name, "<b>甲</b>");
  assert.equal((await api("GET", `/tables/${data.id}`)).status, 200);
});

test("網頁與安全標頭", async () => {
  for (const [path, type] of [["/", "text/html"], ["/t/abc", "text/html"], ["/app.js", "text/javascript"], ["/style.css", "text/css"]]) {
    const response = await fetch(server.url + path);
    assert.equal(response.status, 200);
    assert.ok(response.headers.get("content-type").startsWith(type));
    assert.match(response.headers.get("content-security-policy"), /default-src 'self'/);
    assert.equal(response.headers.get("referrer-policy"), "no-referrer");
  }
});

test("伺服器重新啟動後資料還在", async (t) => {
  const folder = await mkdtemp(join(tmpdir(), "banzhuo-"));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const database = join(folder, "test.db");

  const first = await startServer({ database });
  const created = await api("POST", "/tables", { name: "長期桌", members: ["小明", "小華"] }, first.url);
  await first.stop();

  const second = await startServer({ database });
  t.after(() => second.stop());
  assert.deepEqual((await api("GET", `/tables/${created.data.id}`, undefined, second.url)).data, created.data);
});
