// 入口：處理 /api/，並把每個房間的請求交給它專屬的 Durable Object。
import { renderSVG } from "uqr";
import { digest, isCode, randomCode, randomKey, RuleError, text } from "./rules.js";

export { Room } from "./room.js";

const json = (data, status = 200) => Response.json(data, { status, headers: { "Cache-Control": "no-store" } });

async function createRoom(request, env) {
  if (Number(request.headers.get("Content-Length") ?? 0) > 2000) throw new RuleError("內容太長");
  const body = await request.json().catch(() => null);
  const title = text(body?.title, "房間名稱", 40);
  const hostKey = randomKey(); // 只有開房間的人拿得到；伺服器只保存雜湊值
  const hostHash = await digest(hostKey);
  for (let attempt = 0; attempt < 5; attempt += 1) {
    const code = randomCode();
    if (await env.ROOM.getByName(code).create(title, hostHash)) return json({ code, hostKey }, 201);
  }
  return json({ error: "暫時無法開房間，請再試一次" }, 503);
}

function connect(request, room, url) {
  if (request.headers.get("Upgrade") !== "websocket") return json({ error: "這個網址只能用 WebSocket 連線" }, 426);
  // 瀏覽器一定會帶 Origin；不是從本站網頁發出的就拒絕
  const origin = request.headers.get("Origin");
  if (origin && origin !== url.origin) return json({ error: "不允許從其他網站連線" }, 403);
  return room.fetch(request);
}

async function route(request, env) {
  const url = new URL(request.url);
  if (url.pathname === "/api/rooms") {
    return request.method === "POST" ? createRoom(request, env) : json({ error: "請用 POST" }, 405);
  }
  const match = url.pathname.match(/^\/api\/rooms\/([^/]+)(\/ws|\/qr\.svg)?$/);
  if (!match || !isCode(match[1])) return json({ error: "找不到這個房間，請確認代碼" }, 404);
  if (request.method !== "GET") return json({ error: "請用 GET" }, 405);

  const [, code, action] = match;
  if (action === "/qr.svg") {
    return new Response(renderSVG(`${url.origin}/r/${code}`, { border: 2 }), {
      headers: { "Content-Type": "image/svg+xml", "Cache-Control": "max-age=86400" },
    });
  }
  const room = env.ROOM.getByName(code);
  if (action === "/ws") return connect(request, room, url);
  const title = await room.title();
  return title === null ? json({ error: "找不到這個房間，可能已經結束" }, 404) : json({ code, title });
}

export default {
  async fetch(request, env) {
    try {
      return await route(request, env);
    } catch (error) {
      if (error instanceof RuleError) return json({ error: error.message }, 422);
      console.error(JSON.stringify({ message: "請求失敗", error: String(error) }));
      return json({ error: "系統暫時無法處理，請稍後再試" }, 500);
    }
  },
};
