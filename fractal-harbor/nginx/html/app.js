"use strict";

const GRID = 8;
const SIZE = 96;
const PLACES = {
  full: { cx: -0.75, cy: 0, width: 2.8 },
  seahorse: { cx: -0.7453, cy: 0.1127, width: 0.0075 },
  spiral: { cx: -0.761574, cy: -0.0847596, width: 0.0009 },
};
// 貨櫃常見的顏色。第二個值是上面文字的顏色
const PAINT = [["#d9541e", "#fff"], ["#1e5aa8", "#fff"], ["#e0a800", "#1c2326"], ["#2f7d4f", "#fff"],
  ["#7a3e8e", "#fff"], ["#0f8a94", "#fff"], ["#a32035", "#fff"], ["#5b6670", "#fff"]]; // prettier-ignore

const $ = (id) => document.getElementById(id);
const image = $("image").getContext("2d");
const labels = $("labels").getContext("2d");
const palette = Array.from({ length: 256 }, (_, i) =>
  i === 0 ? [10, 14, 24] : [0.62, 0.72, 0.85].map((shift, c) => 40 + 205 * (0.5 - 0.5 * Math.cos(2 * Math.PI * ((i / 255) * (2 - c * 0.15) + shift)))),
);

let current = null; // 目前顯示的圖
let drawn = new Set(); // 已經畫到畫布上的圖塊
let paint = new Map(); // 容器 ID -> 顏色

async function call(path, options) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `伺服器回應 ${response.status}`);
  return body;
}

const colorOf = (worker) => {
  if (!paint.has(worker)) paint.set(worker, PAINT[paint.size % PAINT.length]);
  return paint.get(worker);
};

function say(text, failed = false) {
  $("status").textContent = text;
  $("status").classList.toggle("failed", failed);
}

// ---- 畫圖 ----

async function drawTile(render, tile) {
  const response = await fetch(`/api/renders/${render.id}/tiles/${tile.n}`);
  if (!response.ok) throw new Error("圖塊讀取失敗");
  const pixels = new Uint8Array(await response.arrayBuffer());
  if (current?.id !== render.id) return; // 等待期間已經換成別張圖
  const data = new ImageData(SIZE, SIZE);
  pixels.forEach((value, i) => data.data.set([...palette[value], 255], i * 4));
  image.putImageData(data, (tile.n % GRID) * SIZE, Math.floor(tile.n / GRID) * SIZE);
}

function drawLabels(render) {
  labels.clearRect(0, 0, 768, 768);
  if (!$("show").checked) return;
  labels.font = "bold 13px ui-monospace, Consolas, monospace";
  for (const tile of render.tiles) {
    if (!tile.worker) continue;
    const [fill, ink] = colorOf(tile.worker);
    const x = (tile.n % GRID) * SIZE;
    const y = Math.floor(tile.n / GRID) * SIZE;
    labels.globalAlpha = tile.done ? 0.32 : 0.75;
    labels.fillStyle = fill;
    labels.fillRect(x, y, SIZE, SIZE);
    labels.globalAlpha = 1;
    labels.strokeStyle = fill;
    labels.lineWidth = 3;
    labels.strokeRect(x + 1.5, y + 1.5, SIZE - 3, SIZE - 3);
    labels.fillRect(x, y, 48, 19);
    labels.fillStyle = ink;
    labels.fillText(tile.worker.slice(0, 5), x + 5, y + 14);
    if (tile.attempts > 1) labels.fillText("重做", x + 5, y + 36);
  }
}

function describe(render) {
  const done = render.tiles.filter((tile) => tile.done);
  const count = new Set(done.map((tile) => tile.worker)).size;
  const seconds = render.seconds.toFixed(1);
  if (render.finished) return say(`${count} 個容器花了 ${seconds} 秒畫完第 ${render.id} 張圖`);
  if (!render.tiles.some((tile) => tile.worker)) return say(`第 ${render.id} 張圖排隊中，等待容器領取`);
  say(`第 ${render.id} 張圖：完成 ${done.length} / 64 塊，已經 ${seconds} 秒`);
}

async function show(id) {
  current = { id };
  drawn = new Set();
  image.fillStyle = "#0a0e18";
  image.fillRect(0, 0, 768, 768);
  labels.clearRect(0, 0, 768, 768);
  let failures = 0;
  while (current?.id === id) {
    try {
      const render = await call(`/api/renders/${id}`);
      if (current?.id !== id) return;
      current = render;
      const fresh = render.tiles.filter((tile) => tile.done && !drawn.has(tile.n));
      await Promise.all(fresh.map((tile) => drawTile(render, tile).then(() => drawn.add(tile.n))));
      if (current?.id !== id) return;
      drawLabels(render);
      describe(render);
      failures = 0;
      if (render.finished && drawn.size === 64) return refresh();
    } catch (error) {
      if (current?.id !== id) return;
      failures += 1;
      say(`${error.message}，正在重試`, true);
    }
    await new Promise((resolve) => setTimeout(resolve, failures ? 2000 : 300));
  }
}

async function start(view) {
  try {
    const { id } = await call("/api/renders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...view, maxIter: Number($("detail").value) }),
    });
    show(id);
  } catch (error) {
    say(error.message, true);
  }
}

const viewOf = () => (current?.width ? { cx: current.cx, cy: current.cy, width: current.width } : PLACES.full);

// ---- 容器與紀錄 ----

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function showWorkers(workers) {
  const mine = {};
  for (const tile of current?.tiles ?? []) if (tile.done) mine[tile.worker] = (mine[tile.worker] ?? 0) + 1;
  const alive = workers.filter((worker) => worker.alive);
  $("workers").replaceChildren(
    ...workers.map((worker) => {
      const item = element("li", undefined, worker.alive ? "" : "gone");
      const [fill, ink] = colorOf(worker.name);
      if (worker.alive) item.style.cssText = `background-color:${fill};color:${ink}`;
      item.append(
        element("b", worker.name),
        element("span", worker.alive ? `這張圖 ${mine[worker.name] ?? 0} 塊` : "已停止"),
        element("span", worker.tiles ? `累計 ${worker.tiles} 塊，平均 ${Math.round(worker.avg_ms)} 毫秒` : "還沒算過"),
      );
      return item;
    }),
  );
  if (!workers.length) $("workers").append(element("li", "沒有計算容器。執行 docker compose up -d 來啟動。", "gone"));
  $("victim").textContent = alive[0]?.name ?? "容器ID";
  setLive("worker", alive.length ? `Rust，${alive.length} 個執行中` : "沒有執行中", alive.length > 0);
}

function setLive(service, text, ok) {
  const group = document.querySelector(`[data-service="${service}"]`);
  group.querySelector(".live").textContent = text;
  group.classList.toggle("ok", ok);
}

function showHistory(rows) {
  if (!rows.length) return;
  $("history").replaceChildren(
    ...rows.map((row) => {
      const line = element("tr");
      const cells = [row.id, row.max_iter.toLocaleString("en-US"), row.workers, `${row.seconds.toFixed(1)} 秒`,
        `${row.work_seconds.toFixed(1)} 秒`, `${row.speedup?.toFixed(1)} 倍`, row.retried]; // prettier-ignore
      line.append(...cells.map((text) => element("td", text)));
      return line;
    }),
  );
}

async function refresh() {
  const check = (service, path) =>
    call(path).then(
      (info) => (setLive(service, `${info.version}（${info.host.slice(0, 5)}）`, true), info),
      () => setLive(service, "沒有回應", false),
    );
  const [, api] = await Promise.all([
    check("nginx", "/edge/health"),
    check("api", "/api/health"),
    check("stats", "/stats/health"),
    call("/stats/workers").then(showWorkers, () => {}),
    call("/stats/renders").then(showHistory, () => {}),
  ]);
  setLive("db", api ? api.database.version : "沒有回應", Boolean(api));
}

// ---- 操作 ----

for (const button of document.querySelectorAll("[data-place]")) {
  button.addEventListener("click", () => start(PLACES[button.dataset.place]));
}
$("again").addEventListener("click", () => start(viewOf()));
$("out").addEventListener("click", () => {
  const view = viewOf();
  start({ ...view, width: Math.min(4, view.width * 4) });
});
$("show").addEventListener("change", () => current?.tiles && drawLabels(current));
$("controls").addEventListener("submit", (event) => event.preventDefault());
$("image").addEventListener("click", (event) => {
  const box = $("image").getBoundingClientRect();
  const { cx, cy, width } = viewOf();
  start({
    cx: cx + ((event.clientX - box.left) / box.width - 0.5) * width,
    cy: cy + ((event.clientY - box.top) / box.height - 0.5) * width,
    width: Math.max(1e-12, width / 4),
  });
});

async function open() {
  try {
    const { id } = await call("/api/renders/latest");
    if (id) show(id);
    else start(PLACES.full);
  } catch (error) {
    say(`${error.message}，系統可能還在啟動`, true);
    setTimeout(open, 2000);
  }
}

open();
(async () => {
  for (;;) {
    if (!document.hidden) await refresh();
    await new Promise((resolve) => setTimeout(resolve, 2000));
  }
})();
