// 接收畫圖工作，切成 64 塊放進資料庫；真正的計算由 worker 負責。
import { createServer } from "node:http";
import { hostname } from "node:os";
import pg from "pg";

const TILES = 64;
const KEEP = 20; // 只保留最近幾張圖
const MAX_WAITING = 3; // 同時最多幾張圖在排隊
const DETAIL = [1000, 5000, 20000];

const pool = new pg.Pool({ max: 5, connectionTimeoutMillis: 3000 }); // 連線資訊來自 PGHOST 等環境變數
pool.on("error", (error) => console.error("資料庫連線中斷：", error.message)); // 沒有處理的話，db 重啟會讓整個程式結束

class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function readJson(request) {
  let text = "";
  for await (const chunk of request) {
    text += chunk;
    if (text.length > 4096) throw new HttpError(413, "內容太長");
  }
  try {
    return JSON.parse(text) ?? {};
  } catch {
    throw new HttpError(400, "內容不是有效的 JSON");
  }
}

function checkRender({ cx, cy, width, maxIter }) {
  const within = (value, low, high) => typeof value === "number" && value >= low && value <= high;
  if (!within(cx, -3, 3) || !within(cy, -3, 3)) throw new HttpError(400, "座標要在 -3 到 3 之間");
  if (!within(width, 1e-12, 4)) throw new HttpError(400, "寬度要在 1e-12 到 4 之間");
  if (!DETAIL.includes(maxIter)) throw new HttpError(400, `精細度只能是 ${DETAIL.join("、")}`);
  return [cx, cy, width, maxIter];
}

async function createRender(values) {
  const client = await pool.connect();
  try {
    await client.query("BEGIN");
    await client.query("SELECT pg_advisory_xact_lock(1)"); // 同時送出時一個一個來，排隊上限才準確
    const waiting = await client.query("SELECT count(*)::int AS n FROM renders WHERE finished_at IS NULL");
    if (waiting.rows[0].n >= MAX_WAITING) throw new HttpError(429, "排隊的圖太多了，請等前面的畫完");
    const { rows } = await client.query(
      "INSERT INTO renders (cx, cy, width, max_iter) VALUES ($1, $2, $3, $4) RETURNING id",
      values,
    );
    await client.query("INSERT INTO tiles (render_id, n) SELECT $1, generate_series(0, $2::int - 1)", [rows[0].id, TILES]);
    await client.query("DELETE FROM renders WHERE id <= $1::bigint - $2::int AND finished_at IS NOT NULL", [rows[0].id, KEEP]);
    await client.query("COMMIT");
    return { id: Number(rows[0].id) };
  } catch (error) {
    await client.query("ROLLBACK").catch(() => {});
    throw error;
  } finally {
    client.release();
  }
}

async function getRender(id) {
  const render = await pool.query(
    `SELECT id::int, cx, cy, width, max_iter AS "maxIter", finished_at IS NOT NULL AS finished,
            extract(epoch FROM coalesce(finished_at, now()) - created_at)::float AS seconds
     FROM renders WHERE id = $1`,
    [id],
  );
  if (!render.rows.length) throw new HttpError(404, "找不到這張圖");
  const tiles = await pool.query(
    "SELECT n, worker, attempts, done_at IS NOT NULL AS done, ms FROM tiles WHERE render_id = $1 ORDER BY n",
    [id],
  );
  return { ...render.rows[0], tiles: tiles.rows };
}

async function getPixels(id, n) {
  const { rows } = await pool.query("SELECT pixels FROM tiles WHERE render_id = $1 AND n = $2 AND done_at IS NOT NULL", [id, n]);
  if (!rows.length) throw new HttpError(404, "這一塊還沒畫好");
  return rows[0].pixels;
}

async function health() {
  const { rows } = await pool.query("SHOW server_version");
  return {
    service: "api", version: process.version.slice(1), host: hostname(),
    database: { service: "db", version: rows[0].server_version.split(" ")[0] },
  }; // prettier-ignore
}

async function route(request) {
  const { method } = request;
  const { pathname } = new URL(request.url, "http://api");
  let match;
  if (method === "GET" && pathname === "/api/health") return health();
  if (method === "POST" && pathname === "/api/renders") return createRender(checkRender(await readJson(request)));
  if (method === "GET" && pathname === "/api/renders/latest") {
    const { rows } = await pool.query("SELECT max(id)::int AS id FROM renders");
    return rows[0];
  }
  if (method === "GET" && (match = pathname.match(/^\/api\/renders\/(\d{1,15})$/))) return getRender(match[1]);
  if (method === "GET" && (match = pathname.match(/^\/api\/renders\/(\d{1,15})\/tiles\/(\d{1,2})$/))) return getPixels(match[1], match[2]);
  throw new HttpError(404, "沒有這個網址");
}

createServer(async (request, response) => {
  try {
    const result = await route(request);
    const binary = Buffer.isBuffer(result);
    response.writeHead(200, {
      "Content-Type": binary ? "application/octet-stream" : "application/json; charset=utf-8",
      "Cache-Control": binary ? "max-age=3600" : "no-store",
    });
    response.end(binary ? result : JSON.stringify(result));
  } catch (error) {
    if (!(error instanceof HttpError)) console.error(error);
    const known = error instanceof HttpError;
    response.writeHead(known ? error.status : 503, { "Content-Type": "application/json; charset=utf-8" });
    response.end(JSON.stringify({ error: known ? error.message : "資料庫暫時無法使用" }));
  }
}).listen(3000, () => console.log(`api 啟動，容器 ${hostname()}`));
