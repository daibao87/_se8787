"use strict";

const main = document.getElementById("main");
const alertBox = document.getElementById("alert");
const RECENT = "banzhuo-recent";
const money = (value) => value.toLocaleString("en-US");

// ---- 共用工具 ----

/** 建立元素。文字一律當成純文字，使用者輸入的名字不會變成 HTML。 */
function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value" || key === "checked") node[key] = value;
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== false && child !== undefined));
  return node;
}

function svg(tag, props, ...children) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

function showError(message = "") {
  alertBox.textContent = message;
  alertBox.hidden = !message;
}

async function call(method, path, body) {
  let response;
  try {
    response = await fetch(`/api/tables${path}`, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("連不上伺服器，請檢查網路後再試一次");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "系統暫時無法處理，請稍後再試");
  return data;
}

/** 執行期間停用按鈕，避免連點送出兩次。失敗時顯示原因並保留表單內容。 */
async function submit(button, action) {
  button.disabled = true;
  showError();
  try {
    await action();
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
}

function recent(update) {
  try {
    const list = JSON.parse(localStorage.getItem(RECENT)) ?? [];
    if (update) localStorage.setItem(RECENT, JSON.stringify([update, ...list.filter((t) => t.id !== update.id)].slice(0, 5)));
    return list;
  } catch {
    return []; // 無痕模式或資料損壞時，只是少了「最近的桌」
  }
}

// ---- 圓桌圖 ----

function drawTable(members, transfers, center) {
  const seat = new Map(
    members.map((member, i) => {
      const angle = (i / members.length) * 2 * Math.PI - Math.PI / 2;
      const at = (radius) => [300 + radius * Math.cos(angle), 300 + radius * Math.sin(angle)];
      return [member.id, at];
    }),
  );
  const size = members.length > 14 ? 20 : 31;
  const arrows = transfers.flatMap(({ from, to, amount }) => {
    const [x1, y1] = seat.get(from)(168);
    const [x2, y2] = seat.get(to)(168);
    // 往圓心彎，避免箭頭互相重疊；標籤放在曲線中點
    const [cx, cy] = [300 + ((x1 + x2) / 2 - 300) * 0.55, 300 + ((y1 + y2) / 2 - 300) * 0.55];
    const [lx, ly] = [(x1 + 2 * cx + x2) / 4, (y1 + 2 * cy + y2) / 4];
    const parts = [svg("path", { d: `M${x1} ${y1}Q${cx} ${cy} ${x2} ${y2}`, class: "arrow", "marker-end": "url(#head)" })];
    if (transfers.length <= 6) {
      const width = 22 + money(amount).length * 10;
      parts.push(svg("rect", { x: lx - width / 2, y: ly - 14, width, height: 28, rx: 3, class: "tag" }),
        svg("text", { x: lx, y: ly + 6, class: "tag-text" }, money(amount))); // prettier-ignore
    }
    return parts;
  });
  const head = svg("marker", { id: "head", viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 5, markerHeight: 5, orient: "auto" },
    svg("path", { d: "M0 0L10 5L0 10Z" })); // prettier-ignore
  const seats = members.flatMap((member) => {
    const at = seat.get(member.id);
    const [x, y] = at(214);
    const [bx, by] = at(214 + size + 24);
    const side = Math.round((x - 300) / 214); // -1 左、0 中、1 右：左右兩側的金額往外延伸，才不會壓到人名
    const anchor = { "-1": "end", 0: "middle", 1: "start" }[side];
    const mx = side ? x + side * (size + 7) : bx;
    const my = Math.abs(x - 300) > 200 ? y : by;
    const state = member.balance > 0 ? "plus" : member.balance < 0 ? "minus" : "even";
    const name = [...member.name];
    return [
      svg("circle", { cx: x, cy: y, r: size, class: `seat ${state}` }),
      svg("text", { x, y: y + 6, class: "seat-name" }, name.length > 3 ? `${name.slice(0, 2).join("")}…` : member.name),
      member.balance ? svg("text", { x: mx, y: my + 6, class: `seat-money ${state} ${anchor}` }, `${member.balance > 0 ? "+" : ""}${money(member.balance)}`) : "",
    ];
  });
  return svg("svg", { viewBox: "-50 0 700 600", class: "round", "aria-hidden": "true" },
    svg("defs", {}, head), svg("circle", { cx: 300, cy: 300, r: 172, class: "cloth" }), svg("circle", { cx: 300, cy: 300, r: 158, class: "hem" }),
    ...arrows, ...(center ? [svg("circle", { cx: 300, cy: 300, r: 62, class: "tray" }), svg("text", { x: 300, y: 294, class: "tray-label" }, center[0]), svg("text", { x: 300, y: 320, class: "tray-money" }, center[1])] : []),
    ...seats); // prettier-ignore
}

// ---- 首頁 ----

function homePage() {
  document.title = "辦桌分帳";
  const names = h("div", { class: "names" });
  const picture = h("div", { class: "picture" });
  const inputs = () => [...names.querySelectorAll("input")];
  const redraw = () =>
    picture.replaceChildren(drawTable(inputs().map((input, id) => ({ id, name: input.value.trim(), balance: 0 })), [], null));
  const addName = () => {
    const input = h("input", { "aria-label": `第 ${inputs().length + 1} 個人的名字`, maxlength: 20, autocomplete: "off", oninput: redraw });
    names.append(input);
    redraw();
    return input;
  };
  for (let i = 0; i < 4; i += 1) addName();

  const title = h("input", { id: "title", maxlength: 40, required: true, placeholder: "例如：週五海產店", autocomplete: "off" });
  const button = h("button", { class: "main" }, "開桌");
  const form = h("form", { onsubmit: (event) => {
      event.preventDefault();
      submit(button, async () => {
        const members = inputs().map((input) => input.value.trim()).filter(Boolean);
        const table = await call("POST", "", { name: title.value, members });
        location.assign(`/t/${table.id}`);
      });
    } },
    h("label", { for: "title" }, "這一桌叫什麼"), title,
    h("fieldset", {}, h("legend", {}, "有誰"), names,
      h("button", { type: "button", onclick: () => addName().focus() }, "多一個人")),
    button); // prettier-ignore

  const list = recent();
  main.className = "home";
  main.replaceChildren(
    h("section", {}, h("h1", {}, "吃完再算，算得清楚"),
      h("p", {}, "記下誰先付了多少，最後告訴你誰該給誰。把網址傳給朋友，大家都能一起記。"), form,
      list.length > 0 && h("section", { class: "recent" }, h("h2", {}, "最近的桌"),
        h("ul", {}, list.map((table) => h("li", {}, h("a", { href: `/t/${encodeURIComponent(table.id)}` }, table.name)))))),
    picture); // prettier-ignore
}

// ---- 一桌 ----

function tablePage(table) {
  const base = `/${table.id}`;
  const nameOf = (id) => table.members.find((member) => member.id === id)?.name ?? "";
  const update = (next) => tablePage(next);
  document.title = `${table.name}｜辦桌分帳`;
  recent({ id: table.id, name: table.name });

  const copy = h("button", { type: "button", onclick: async () => {
    try {
      await navigator.clipboard.writeText(location.href);
      copy.textContent = "已複製";
    } catch {
      window.prompt("複製這個網址傳給朋友", location.href);
    }
  } }, "複製網址"); // prettier-ignore

  const transfers = table.transfers.length
    ? h("ul", { class: "transfers", "aria-label": "還款清單" }, table.transfers.map((transfer) => {
        const button = h("button", { type: "button", onclick: () =>
          submit(button, async () => update(await call("POST", `${base}/payments`, transfer))) }, "已付清"); // prettier-ignore
        return h("li", {}, h("span", {}, h("b", {}, nameOf(transfer.from)), " 給 ", h("b", {}, nameOf(transfer.to)), " ",
          h("strong", {}, money(transfer.amount)), " 元"), button);
      }))
    : h("p", { class: "clear" }, table.entries.length ? "都結清了" : "還沒有帳。先記下第一筆花費吧。"); // prettier-ignore

  main.className = "table";
  main.replaceChildren(
    h("div", { class: "head" }, h("h1", {}, table.name), copy),
    h("section", { class: "picture" }, drawTable(table.members, table.transfers, ["總共花了", money(table.total)]), h("h2", {}, "誰該給誰"), transfers),
    h("section", { class: "work" }, expenseForm(table, base, update), entryList(table, base, nameOf, update), memberForm(base, update)),
  ); // prettier-ignore
}

function expenseForm(table, base, update) {
  const title = h("input", { id: "item", maxlength: 40, required: true, autocomplete: "off", placeholder: "例如：合菜" });
  const amount = h("input", { id: "amount", type: "number", inputmode: "numeric", min: 1, max: 10000000, step: 1, required: true });
  const payer = h("select", { id: "payer" }, table.members.map((member) => h("option", { value: member.id }, member.name)));
  const hint = h("p", { class: "hint", role: "status" });
  const rows = table.members.map((member) => {
    const check = h("input", { type: "checkbox", checked: true, "aria-label": `${member.name}要分攤` });
    const weight = h("input", { type: "number", inputmode: "numeric", min: 1, max: 100, step: 1, value: "1", "aria-label": `${member.name}的份數` });
    check.addEventListener("change", () => (weight.disabled = !check.checked));
    return { id: member.id, check, weight, node: h("li", {}, h("label", {}, check, member.name), h("span", {}, weight, "份")) };
  });
  const weights = () => Object.fromEntries(rows.filter((row) => row.check.checked).map((row) => [row.id, Number(row.weight.value)]));
  const refresh = () => {
    const sum = Object.values(weights()).reduce((a, b) => a + b, 0);
    const each = Number(amount.value) / sum;
    hint.textContent = sum > 0 && each > 0 ? `共 ${sum} 份，每份約 ${money(Math.round(each))} 元` : "";
  };
  const button = h("button", { class: "main" }, "記下來");
  return h("form", { class: "record", "aria-label": "新增花費", oninput: refresh, onsubmit: (event) => {
      event.preventDefault();
      submit(button, async () =>
        update(await call("POST", `${base}/expenses`, {
          title: title.value, amount: Number(amount.value), payer: Number(payer.value), weights: weights(),
        })));
    } },
    h("h2", {}, "記一筆"),
    h("div", { class: "fields" },
      h("div", {}, h("label", { for: "item" }, "項目"), title), h("div", {}, h("label", { for: "amount" }, "金額"), amount),
      h("div", {}, h("label", { for: "payer" }, "誰先付的"), payer)),
    h("fieldset", {}, h("legend", {}, "誰要分攤"), h("ul", { class: "people" }, rows.map((row) => row.node))), hint, button); // prettier-ignore
}

function entryList(table, base, nameOf, update) {
  if (!table.entries.length) return null;
  return h("section", {}, h("h2", {}, "帳目"), h("ul", { class: "entries", "aria-label": "帳目" }, table.entries.map((entry) => {
    const button = h("button", { type: "button", "aria-label": `刪除${entry.title}`, onclick: () => {
      if (!window.confirm(`確定要刪除「${entry.title}」${money(entry.amount)} 元嗎？`)) return;
      submit(button, async () => update(await call("DELETE", `${base}/entries/${entry.id}`)));
    } }, "刪除");
    const paid = entry.kind === "payment";
    return h("li", { class: entry.kind },
      h("div", {}, h("b", {}, entry.title),
        h("small", {}, paid ? `${nameOf(entry.payer)} 付給 ${nameOf(entry.shares[0].member)}`
          : `${nameOf(entry.payer)} 先付。${entry.shares.map((share) => `${nameOf(share.member)} ${money(share.amount)}`).join("、")}`)),
      h("strong", {}, money(entry.amount)), button);
  }))); // prettier-ignore
}

function memberForm(base, update) {
  const name = h("input", { id: "newcomer", maxlength: 20, required: true, autocomplete: "off" });
  const button = h("button", {}, "加入");
  return h("form", { class: "newcomer", onsubmit: (event) => {
      event.preventDefault();
      submit(button, async () => update(await call("POST", `${base}/members`, { name: name.value })));
    } }, h("label", { for: "newcomer" }, "晚到的朋友"), h("div", {}, name, button)); // prettier-ignore
}

// ---- 進入點 ----

async function open() {
  const match = location.pathname.match(/^\/t\/([0-9a-f]+)$/);
  if (!match) return homePage();
  try {
    tablePage(await call("GET", `/${match[1]}`));
  } catch (error) {
    main.className = "home";
    main.replaceChildren(h("section", {}, h("h1", {}, "打不開這一桌"), h("p", {}, error.message), h("p", {}, h("a", { href: "/" }, "回首頁開新的一桌"))));
  }
}

// 切回這個分頁時更新朋友記的帳。正在填表單就不更新，免得打到一半的內容消失
document.addEventListener("visibilitychange", () => {
  const typing = [...document.querySelectorAll("#item, #amount, #newcomer")].some((input) => input.value);
  if (!document.hidden && main.className === "table" && !typing) open();
});
open();
