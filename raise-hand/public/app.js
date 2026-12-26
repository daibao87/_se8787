"use strict";

const main = document.getElementById("main");
const alertBox = document.getElementById("alert");
const LETTERS = "ABCDEF";
const READY_MADE = [
  ["聽懂了嗎？", ["懂了", "一點點", "聽不懂"]],
  ["這個說法對嗎？", ["對", "錯"]],
  ["速度可以嗎？", ["太快", "剛好", "太慢"]],
];

// ---- 共用工具 ----

/** 建立元素。文字一律當成純文字，使用者輸入的內容不會變成 HTML。 */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value") node.value = value;
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child != null && child !== false));
  return node;
}

/** 更新一塊畫面，並讓鍵盤焦點留在同一個按鈕上。 */
function fill(box, ...children) {
  const key = box.contains(document.activeElement) && document.activeElement.dataset.key;
  box.replaceChildren(...children.flat().filter((child) => child != null && child !== false));
  if (key) box.querySelector(`[data-key="${key}"]`)?.focus();
}

const memory = new Map();
const store = {
  get(key) {
    try {
      return localStorage.getItem(key) ?? memory.get(key) ?? null;
    } catch {
      return memory.get(key) ?? null;
    }
  },
  set(key, value) {
    memory.set(key, value); // 無痕模式不能存檔時，至少這次開著的期間有效
    try {
      localStorage.setItem(key, value);
    } catch {
      /* 已存在 memory */
    }
  },
};

function me() {
  let id = store.get("raise-hand-me");
  if (!/^[0-9a-f]{32}$/.test(id ?? "")) {
    id = [...crypto.getRandomValues(new Uint8Array(16))].map((byte) => byte.toString(16).padStart(2, "0")).join("");
    store.set("raise-hand-me", id);
  }
  return id;
}

let alertTimer;
function say(message, stay = false) {
  clearTimeout(alertTimer);
  alertBox.textContent = message;
  alertBox.hidden = !message;
  if (message && !stay) alertTimer = setTimeout(() => (alertBox.hidden = true), 5000);
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(`/api/rooms${path}`, options);
  } catch {
    throw new Error("連不上伺服器，請檢查網路後再試一次");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "系統暫時無法處理，請稍後再試");
  return data;
}

async function busy(button, action) {
  button.disabled = true;
  say("");
  try {
    await action();
  } catch (error) {
    say(error.message);
  } finally {
    button.disabled = false;
  }
}

// ---- 首頁 ----

function homePage(message) {
  document.title = "舉手";
  main.className = "home";
  const code = h("input", { id: "code", inputmode: "numeric", maxlength: 7, autocomplete: "off", placeholder: "000000", required: true });
  const enter = h("button", { class: "main" }, "加入");
  const title = h("input", { id: "title", maxlength: 40, autocomplete: "off", placeholder: "例如：軟體工程", required: true });
  const create = h("button", { class: "main" }, "開房間");
  main.replaceChildren(
    h("header", {}, h("h1", {}, "舉手"), h("p", {}, "不用出聲，也能讓老師知道你懂不懂。")),
    h("form", { class: "card", onsubmit: (event) => {
        event.preventDefault();
        busy(enter, async () => {
          const clean = code.value.replace(/\D/g, "");
          await api(`/${clean || "0"}`);
          location.assign(`/r/${clean}`);
        });
      } }, h("label", { for: "code" }, "輸入老師給的 6 位數代碼"), h("div", { class: "join" }, code, enter)),
    h("form", { class: "card", onsubmit: (event) => {
        event.preventDefault();
        busy(create, async () => {
          const room = await api("", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: title.value }) });
          store.set(`raise-hand-host-${room.code}`, room.hostKey);
          location.assign(`/r/${room.code}`);
        });
      } }, h("label", { for: "title" }, "我是老師，要開新房間"), h("div", { class: "join" }, title, create)),
  ); // prettier-ignore
  if (message) say(message, true);
}

// ---- 房間連線 ----

function roomPage(code) {
  let socket;
  let failures = 0;
  let finished = false;
  let view = null;
  const mine = { votes: {}, likes: [] };
  const send = (message) => {
    if (socket?.readyState === WebSocket.OPEN) return socket.send(JSON.stringify(message)), true;
    say("還沒連上線，請稍等一下再按", false);
    return false;
  };
  let state;

  function connect() {
    socket = new WebSocket(`${location.origin.replace("http", "ws")}/api/rooms/${code}/ws`);
    const current = socket;
    const beat = setInterval(() => current.readyState === WebSocket.OPEN && current.send("ping"), 30000);
    current.addEventListener("open", () => current.send(JSON.stringify({ type: "hello", voter: me(), hostKey: store.get(`raise-hand-host-${code}`) })));
    current.addEventListener("message", ({ data }) => {
      if (data === "pong") return;
      const message = JSON.parse(data);
      if (message.type === "welcome") {
        failures = 0;
        say("");
        view ??= message.host ? hostView(code, send) : guestView(send);
      } else if (message.type === "state") state = message;
      else if (message.type === "mine") Object.assign(mine, message);
      else if (message.type === "error") say(message.message);
      if (view && state) view(state, mine);
    });
    current.addEventListener("close", async (event) => {
      clearInterval(beat);
      if (finished) return;
      if (event.code === 4000) {
        finished = true;
        return homePage("這個房間已經結束");
      }
      failures += 1;
      if (view) say("連線中斷，正在重新連線", true);
      // 分辨是網路不穩，還是房間根本不存在
      try {
        await api(`/${code}`);
      } catch (error) {
        if (/找不到/.test(error.message)) {
          finished = true;
          return homePage(error.message);
        }
        say(error.message, true);
      }
      setTimeout(connect, Math.min(1000 * 2 ** (failures - 1), 15000) * (0.5 + Math.random() / 2));
    });
  }
  main.replaceChildren(h("p", { class: "loading" }, "正在進入房間"));
  connect();
}

function bars(poll, choice) {
  const most = Math.max(...poll.results, 1);
  return h("ol", { class: "bars", "aria-label": "投票結果" }, poll.options.map((option, i) => {
    const count = poll.results[i];
    const share = poll.total ? Math.round((count / poll.total) * 100) : 0;
    const bar = h("span", { class: "bar" });
    bar.style.width = `${(count / most) * 100}%`;
    return h("li", { class: `paint-${i}` }, h("b", { class: "letter" }, LETTERS[i]),
      h("div", {}, h("span", { class: "name" }, option, choice === i && h("em", {}, "你選的")), h("div", { class: "track" }, bar)),
      h("span", { class: "count" }, `${count} 票`, h("small", {}, `${share}%`)));
  })); // prettier-ignore
}

// ---- 參加者（手機）----

function guestView(send) {
  main.className = "guest";
  const title = h("h1");
  const pollBox = h("section", { "aria-label": "投票" });
  const list = h("ul", { class: "questions", "aria-label": "提問" });
  const input = h("textarea", { id: "ask", rows: 2, maxlength: 200, required: true, placeholder: "沒有人會知道是你問的" });
  main.replaceChildren(h("header", {}, title), pollBox,
    h("section", {}, h("form", { onsubmit: (event) => {
        event.preventDefault();
        if (send({ type: "ask", text: input.value })) input.value = "";
      } }, h("label", { for: "ask" }, "匿名提問"), input, h("button", { class: "main" }, "送出問題")), list)); // prettier-ignore

  return (state, mine) => {
    document.title = `${state.title}｜舉手`;
    title.textContent = state.title;
    const poll = state.polls[0];
    if (!poll) fill(pollBox, h("p", { class: "waiting" }, "老師還沒出題。有問題可以先在下面提問。"));
    else if (poll.open) {
      const choice = mine.votes[poll.id];
      fill(pollBox, h("h2", {}, poll.question), h("div", { class: "choices" }, poll.options.map((option, i) =>
        h("button", { type: "button", class: `paint-${i}`, "aria-pressed": String(choice === i), "data-key": `choice-${i}`,
          onclick: () => send({ type: "vote", poll: poll.id, choice: i }) }, h("b", { class: "letter" }, LETTERS[i]), option))),
        h("p", { class: "hint", role: "status" }, choice === undefined ? `${poll.total} 人已作答` : `已送出，結束前都可以改。${poll.total} 人已作答`)); // prettier-ignore
    } else fill(pollBox, h("h2", {}, poll.question), bars(poll, mine.votes[poll.id]), h("p", { class: "hint" }, `投票結束，共 ${poll.total} 人作答`));

    fill(list, state.questions.map((question) => {
      const liked = mine.likes.includes(question.id);
      return h("li", { class: question.answered ? "answered" : "" }, h("p", {}, question.text, question.answered && h("em", {}, "已回答")),
        h("button", { type: "button", class: "like", "aria-pressed": String(liked), "aria-label": `我也想問：${question.text}`, "data-key": `like-${question.id}`,
          onclick: () => send({ type: "like", question: question.id }) }, `我也想問 ${question.likes}`));
    })); // prettier-ignore
  };
}

// ---- 主持人（投影畫面）----

function hostView(code, send) {
  main.className = "host";
  let latest;
  let peek = false; // 投票進行中預設不顯示票數，避免投影出來影響還沒投的人
  const title = h("h1");
  const online = h("p", { class: "online", role: "status" });
  const stage = h("section", { class: "stage", "aria-label": "目前的投票" });
  const list = h("ul", { class: "questions", "aria-label": "提問" });
  const address = `${location.host}`;

  const question = h("input", { id: "question", maxlength: 100, required: true, autocomplete: "off" });
  const options = h("div", { class: "options" });
  const addOption = (value = "") => {
    const n = options.children.length;
    if (n >= 6) return;
    options.append(h("input", { "aria-label": `選項 ${LETTERS[n]}`, placeholder: `選項 ${LETTERS[n]}`, maxlength: 40, autocomplete: "off", value }));
    more.hidden = n >= 5;
  };
  const more = h("button", { type: "button", onclick: () => (addOption(), options.lastChild.focus()) }, "多一個選項");
  const setForm = (text, values) => {
    question.value = text;
    options.replaceChildren();
    values.forEach((value) => addOption(value));
  };
  setForm("", ["", ""]);
  const form = h("form", { class: "new-poll", onsubmit: (event) => {
      event.preventDefault();
      const values = [...options.children].map((input) => input.value.trim());
      if (values.filter(Boolean).length < 2) return say("至少要有 2 個選項");
      peek = false;
      if (send({ type: "poll.create", question: question.value, options: values })) setForm("", ["", ""]);
    } },
    h("h2", {}, "出新題目"),
    h("div", { class: "ready" }, READY_MADE.map(([text, values]) => h("button", { type: "button", onclick: () => setForm(text, values) }, text))),
    h("label", { for: "question" }, "題目"), question, options, h("div", { class: "row" }, more, h("button", { class: "main" }, "開始投票"))); // prettier-ignore

  const end = () => {
    if (window.confirm("確定要結束房間嗎？所有投票和提問都會刪除，無法復原。需要保存的話，請先下載紀錄。")) send({ type: "room.end" });
  };
  main.replaceChildren(
    h("aside", { class: "ticket" }, h("p", {}, "到 ", h("b", {}, address)), h("p", {}, "輸入代碼"), h("p", { class: "code" }, `${code.slice(0, 3)} ${code.slice(3)}`),
      h("img", { src: `/api/rooms/${code}/qr.svg`, alt: "掃描加入房間的 QR code", width: 220, height: 220 }), online),
    h("div", { class: "center" }, title, stage, form),
    h("section", { class: "asks" }, h("h2", {}, "提問"), list,
      h("div", { class: "row tools" }, h("button", { type: "button", onclick: () => download(latest) }, "下載紀錄"), h("button", { type: "button", class: "danger", onclick: end }, "結束房間"))),
  ); // prettier-ignore

  const draw = () => {
    const state = latest;
    document.title = `${state.title}｜舉手`;
    title.textContent = state.title;
    online.textContent = `${state.online} 人在線上`;
    const poll = state.polls[0];
    if (!poll) fill(stage, h("p", { class: "waiting" }, "請大家掃描 QR code 加入，然後在下面出第一題。"));
    else fill(stage, h("h2", {}, poll.question),
      poll.open && !peek
        ? [h("ol", { class: "plain" }, poll.options.map((option, i) => h("li", { class: `paint-${i}` }, h("b", { class: "letter" }, LETTERS[i]), option))),
          h("p", { class: "progress" }, h("strong", {}, poll.total), " 人已作答")]
        : [bars(poll), h("p", { class: "progress" }, h("strong", {}, poll.total), " 人作答")],
      poll.open && h("div", { class: "row" },
        h("button", { type: "button", class: "main", "data-key": "close", onclick: () => send({ type: "poll.close", poll: poll.id }) }, "結束並公布結果"),
        h("button", { type: "button", "data-key": "peek", onclick: () => ((peek = !peek), draw()) }, peek ? "藏起票數" : "先看票數"))); // prettier-ignore
    fill(list, state.questions.length ? state.questions.map((item) =>
      h("li", { class: item.answered ? "answered" : "" }, h("b", { class: "likes", title: "也想問的人數" }, item.likes), h("p", {}, item.text),
        h("div", { class: "row" },
          h("button", { type: "button", "data-key": `done-${item.id}`, onclick: () => send({ type: "question.answered", question: item.id }) }, item.answered ? "改為未回答" : "已回答"),
          h("button", { type: "button", "data-key": `hide-${item.id}`, onclick: () => window.confirm(`確定要移除「${item.text}」嗎？`) && send({ type: "question.hide", question: item.id }) }, "移除"))))
      : h("li", { class: "waiting" }, "還沒有人提問。")); // prettier-ignore
  };
  return (state) => {
    if (latest && state.polls[0]?.id !== latest.polls[0]?.id) peek = false;
    latest = state;
    draw();
  };
}

/** 匯出 CSV。開頭是 = + - @ 的內容前面加單引號，避免 Excel 當成公式執行。 */
function download(state) {
  if (!state) return;
  const cell = (value) => {
    const text = typeof value === "string" && /^[=+\-@\t\r]/.test(value) ? `'${value}` : String(value);
    return `"${text.replaceAll('"', '""')}"`;
  };
  const rows = [["類型", "內容", "選項", "數量"]];
  for (const poll of state.polls.toReversed()) poll.options.forEach((option, i) => rows.push(["投票", poll.question, option, poll.results[i]]));
  for (const question of state.questions) rows.push(["提問", question.text, question.answered ? "已回答" : "未回答", question.likes]);
  const blob = new Blob(["\ufeff" + rows.map((row) => row.map(cell).join(",")).join("\r\n")], { type: "text/csv" });
  const link = h("a", { href: URL.createObjectURL(blob), download: "raise-hand.csv" });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

// ---- 進入點 ----

const match = location.pathname.match(/^\/r\/([1-9]\d{5})\/?$/);
if (match) roomPage(match[1]);
else homePage(location.pathname === "/" ? "" : "找不到這個頁面，請輸入代碼加入房間");
