// 系統測試：透過 HTTP 與 WebSocket 操作真正執行中的服務。
// 設定 TARGET 可以改測已經上線的網站：TARGET=https://raise-hand.xxx.workers.dev npm test
import assert from "node:assert/strict";
import { request } from "node:http";
import { after, before, test } from "node:test";
import { randomKey } from "../src/rules.js";
import { startServer } from "./server.js";

let server;
before(async () => {
  server = process.env.TARGET ? { url: process.env.TARGET.replace(/\/$/, ""), stop() {} } : await startServer();
});
after(() => server?.stop());

const post = (body) =>
  fetch(`${server.url}/api/rooms`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

async function openRoom(title = "軟體工程") {
  const response = await post({ title });
  assert.equal(response.status, 201);
  return response.json();
}

/** 模擬一位使用者。until() 會等到收到符合條件的訊息。 */
async function join(code, { voter = randomKey(), hostKey } = {}) {
  const ws = new WebSocket(`${server.url.replace("http", "ws")}/api/rooms/${code}/ws`);
  const seen = {};
  const waiting = new Set();
  let closed;
  const check = () => waiting.forEach((item) => item.condition(seen) && (waiting.delete(item), clearTimeout(item.timer), item.resolve(seen)));
  ws.addEventListener("message", ({ data }) => {
    const message = JSON.parse(data);
    seen[message.type] = message;
    check();
  });
  ws.addEventListener("close", (event) => ((seen.closed = event.code), check()));
  await new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve);
    ws.addEventListener("error", () => reject(new Error("連線失敗")));
  });
  const user = {
    voter, seen,
    send: (message) => ws.send(typeof message === "string" ? message : JSON.stringify(message)),
    until: (condition) => condition(seen) ? Promise.resolve(seen) : new Promise((resolve, reject) => {
      const item = { condition, resolve };
      item.timer = setTimeout(() => (waiting.delete(item), reject(new Error(`等不到預期的訊息，目前是 ${JSON.stringify(seen)}`))), 8000);
      waiting.add(item);
    }),
    async fails(message, pattern) {
      delete seen.error;
      user.send(message);
      await user.until((s) => s.error);
      assert.match(seen.error.message, pattern);
    },
    leave: () => (closed ??= ws.close()),
  }; // prettier-ignore
  user.send({ type: "hello", voter, hostKey });
  await user.until((s) => s.mine && s.state);
  return user;
}

test("開房間後可以查到名稱，不存在的代碼回 404", async () => {
  const { code, hostKey } = await openRoom(" 軟體工程 ");
  assert.match(code, /^\d{6}$/);
  assert.match(hostKey, /^[0-9a-f]{32}$/);
  assert.deepEqual(await (await fetch(`${server.url}/api/rooms/${code}`)).json(), { code, title: "軟體工程" });
  assert.equal((await fetch(`${server.url}/api/rooms/abc`)).status, 404);
  assert.equal((await post({ title: " " })).status, 422);
  assert.equal((await post(null)).status, 422);
});

test("投票：即時更新、可以改選、結束後才公布", async () => {
  const room = await openRoom();
  const host = await join(room.code, { hostKey: room.hostKey });
  assert.equal(host.seen.welcome.host, true);
  const [a, b, c] = await Promise.all([join(room.code), join(room.code), join(room.code)]);
  await host.until((s) => s.state.online === 3);

  host.send({ type: "poll.create", question: "聽懂了嗎？", options: ["懂", "一點點", "不懂"] });
  await a.until((s) => s.state.polls.length === 1);
  const poll = a.seen.state.polls[0].id;
  a.send({ type: "vote", poll, choice: 0 });
  b.send({ type: "vote", poll, choice: 0 });
  c.send({ type: "vote", poll, choice: 2 });
  await host.until((s) => s.state.polls[0]?.total === 3);
  assert.deepEqual(host.seen.state.polls[0].results, [2, 0, 1]);

  b.send({ type: "vote", poll, choice: 1 }); // 改選不會多一票
  await host.until((s) => s.state.polls[0]?.results?.[1] === 1);
  assert.deepEqual(host.seen.state.polls[0].results, [1, 1, 1]);
  await a.until((s) => s.state.polls[0]?.total === 3);
  assert.equal(a.seen.state.polls[0].results, null); // 進行中，參加者看不到分布

  host.send({ type: "poll.close", poll });
  await a.until((s) => !s.state.polls[0]?.open);
  assert.deepEqual(a.seen.state.polls[0].results, [1, 1, 1]);
  await a.fails({ type: "vote", poll, choice: 1 }, /已經結束/);
});

test("同一個人開兩個分頁只算一人一票，重新連線仍記得選擇", async () => {
  const room = await openRoom();
  const host = await join(room.code, { hostKey: room.hostKey });
  host.send({ type: "poll.create", question: "午餐", options: ["麵", "飯"] });
  await host.until((s) => s.state.polls.length === 1);
  const poll = host.seen.state.polls[0].id;

  const first = await join(room.code);
  const second = await join(room.code, { voter: first.voter });
  first.send({ type: "vote", poll, choice: 0 });
  await host.until((s) => s.state.polls[0]?.results?.[0] === 1);
  second.send({ type: "vote", poll, choice: 1 });
  await host.until((s) => s.state.polls[0]?.results?.[1] === 1);
  assert.equal(host.seen.state.polls[0].total, 1);
  assert.equal(host.seen.state.online, 1);

  first.leave();
  second.leave();
  await host.until((s) => s.state.online === 0);
  const back = await join(room.code, { voter: first.voter });
  assert.equal(back.seen.mine.votes[poll], 1);
});

test("提問：匿名、按讚排序、標示已回答、隱藏", async () => {
  const room = await openRoom();
  const host = await join(room.code, { hostKey: room.hostKey });
  const [a, b] = await Promise.all([join(room.code), join(room.code)]);
  a.send({ type: "ask", text: "會考指標嗎？" });
  await host.until((s) => s.state.questions.length === 1);
  a.send({ type: "ask", text: "作業何時交？" });
  await host.until((s) => s.state.questions.length === 2);
  assert.ok(!JSON.stringify(host.seen).includes(a.voter)); // 連主持人也看不到是誰問的

  const second = host.seen.state.questions[1].id;
  a.send({ type: "like", question: second });
  b.send({ type: "like", question: second });
  await host.until((s) => s.state.questions[0].likes === 2);
  assert.equal(host.seen.state.questions[0].text, "作業何時交？");
  b.send({ type: "like", question: second }); // 再按一次是取消
  await host.until((s) => s.state.questions[0].likes === 1);

  host.send({ type: "question.answered", question: second });
  await a.until((s) => s.state.questions[1]?.answered);
  host.send({ type: "question.hide", question: second });
  await a.until((s) => s.state.questions.length === 1);
});

test("參加者不能做主持人的事", async () => {
  const room = await openRoom();
  const guest = await join(room.code, { hostKey: randomKey() });
  assert.equal(guest.seen.welcome.host, false);
  await guest.fails({ type: "poll.create", question: "?", options: ["1", "2"] }, /只有主持人/);
  await guest.fails({ type: "room.end" }, /只有主持人/);
});

test("錯誤的訊息會說明原因，連線不會中斷", async () => {
  const room = await openRoom();
  const host = await join(room.code, { hostKey: room.hostKey });
  await host.fails("{oops", /格式/);
  await host.fails("null", /不支援/);
  await host.fails({ type: "constructor" }, /不支援/);
  await host.fails("x".repeat(5000), /太長/);
  await host.fails({ type: "poll.create", question: "題目", options: ["一個"] }, /至少/);
  await host.fails({ type: "vote", poll: 99, choice: 0 }, /找不到/);
  await host.fails({ type: "vote", poll: "1 OR 1=1", choice: 0 }, /格式/);
  host.send({ type: "poll.create", question: "題目", options: ["甲", "乙"] });
  await host.until((s) => s.state.polls.length === 1);
  await host.fails({ type: "vote", poll: host.seen.state.polls[0].id, choice: 2 }, /沒有這個選項/);
});

test("一分鐘內最多問 5 題", async () => {
  const room = await openRoom();
  const guest = await join(room.code);
  for (let i = 0; i < 5; i += 1) guest.send({ type: "ask", text: `問題 ${i}` });
  await guest.until((s) => s.state.questions.length === 5);
  await guest.fails({ type: "ask", text: "第 6 題" }, /太快/);
});

test("60 人同時投票，一票都不會少", async () => {
  const room = await openRoom();
  const host = await join(room.code, { hostKey: room.hostKey });
  const people = await Promise.all(Array.from({ length: 60 }, () => join(room.code)));
  host.send({ type: "poll.create", question: "題目", options: ["甲", "乙", "丙"] });
  await Promise.all(people.map((person) => person.until((s) => s.state.polls.length === 1)));
  await host.until((s) => s.state.polls.length === 1);
  const poll = host.seen.state.polls[0].id;
  people.forEach((person, i) => person.send({ type: "vote", poll, choice: i % 3 }));
  await host.until((s) => s.state.polls[0]?.total === 60);
  assert.deepEqual(host.seen.state.polls[0].results, [20, 20, 20]);
  people.forEach((person) => person.leave());
});

test("結束房間後所有人離線，資料刪除", async () => {
  const room = await openRoom();
  const host = await join(room.code, { hostKey: room.hostKey });
  const guest = await join(room.code);
  host.send({ type: "room.end" });
  await guest.until((s) => s.closed);
  assert.equal(guest.seen.closed, 4000);
  assert.equal((await fetch(`${server.url}/api/rooms/${room.code}`)).status, 404);
});

test("QR code、網頁與安全標頭", async () => {
  const { code } = await openRoom();
  const qr = await fetch(`${server.url}/api/rooms/${code}/qr.svg`);
  assert.equal(qr.headers.get("content-type"), "image/svg+xml");
  assert.match(await qr.text(), /^<svg/);
  const page = await fetch(`${server.url}/r/${code}`);
  assert.equal(page.status, 200);
  assert.match(await page.text(), /舉手/);
  assert.match(page.headers.get("content-security-policy") ?? "", /default-src 'self'/);
});

test("拒絕從其他網站發出的連線", { skip: Boolean(process.env.TARGET) }, async () => {
  const { code } = await openRoom();
  const status = await new Promise((resolve, reject) => {
    const call = request(`${server.url}/api/rooms/${code}/ws`, {
      headers: { Connection: "Upgrade", Upgrade: "websocket", "Sec-WebSocket-Version": "13", "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==", Origin: "https://evil.example" },
    });
    call.on("response", (response) => (response.resume(), resolve(response.statusCode)));
    call.on("upgrade", (_, socket) => (socket.destroy(), resolve(101)));
    call.on("error", reject);
    call.end();
  });
  assert.equal(status, 403);
});
