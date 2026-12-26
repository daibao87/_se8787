// 一個房間 = 一個 Durable Object。
// 全世界連到同一個代碼的人都會進到同一個實例，所以不需要另外同步；資料存在它自己的 SQLite。
import { DurableObject } from "cloudflare:workers";
import { digest, isVoter, options, RuleError, text } from "./rules.js";

const KEEP_DAYS = 7;
const MAX_PEOPLE = 300;
const MAX_QUESTIONS = 300;
const MAX_POLLS = 100;
const ASKS_PER_MINUTE = 5;
const BROADCAST_DELAY = 150; // 毫秒。很多人同時投票時合併成一次更新

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.sql = ctx.storage.sql;
    this.pending = null;
    ctx.blockConcurrencyWhile(async () => {
      this.meta = (await ctx.storage.get("meta")) ?? null;
    });
    // 保持連線用的 ping 由平台直接回覆，不會喚醒休眠中的房間
    ctx.setWebSocketAutoResponse(new WebSocketRequestResponsePair("ping", "pong"));
  }

  // ---- 由 worker.js 呼叫 ----

  /** 代碼已被使用時回傳 false。資料表在這裡才建立，隨便猜代碼不會留下資料。 */
  async create(title, hostHash) {
    if (this.meta) return false;
    this.meta = { title, hostHash };
    this.sql.exec(`
      CREATE TABLE polls (id INTEGER PRIMARY KEY, question TEXT NOT NULL, options TEXT NOT NULL, open INTEGER NOT NULL DEFAULT 1);
      CREATE TABLE votes (poll INTEGER NOT NULL, voter TEXT NOT NULL, choice INTEGER NOT NULL, PRIMARY KEY (poll, voter));
      CREATE TABLE questions (id INTEGER PRIMARY KEY, voter TEXT NOT NULL, text TEXT NOT NULL, at INTEGER NOT NULL,
        answered INTEGER NOT NULL DEFAULT 0, hidden INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE likes (question INTEGER NOT NULL, voter TEXT NOT NULL, PRIMARY KEY (question, voter));
    `);
    await this.ctx.storage.put("meta", this.meta);
    await this.ctx.storage.setAlarm(Date.now() + KEEP_DAYS * 86400000);
    return true;
  }

  title() {
    return this.meta?.title ?? null;
  }

  fetch() {
    if (!this.meta) return Response.json({ error: "找不到這個房間，可能已經結束" }, { status: 404 });
    if (this.ctx.getWebSockets().length >= MAX_PEOPLE) return Response.json({ error: "房間已滿" }, { status: 503 });
    const { 0: client, 1: server } = new WebSocketPair();
    this.ctx.acceptWebSocket(server); // 這種寫法讓房間沒人說話時可以休眠，連線不會中斷
    return new Response(null, { status: 101, webSocket: client });
  }

  /** 到期後自動刪除整個房間。 */
  async alarm() {
    await this.end();
  }

  async end() {
    clearTimeout(this.pending);
    this.pending = null;
    this.meta = null;
    for (const ws of this.ctx.getWebSockets()) ws.close(4000, "ended");
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
  }

  // ---- WebSocket ----

  async webSocketMessage(ws, data) {
    if (!this.meta) return;
    try {
      if (typeof data !== "string" || data.length > 4000) throw new RuleError("內容太長");
      let message;
      try {
        message = JSON.parse(data);
      } catch {
        throw new RuleError("內容格式不正確");
      }
      await this.handle(ws, message ?? {});
    } catch (error) {
      if (!(error instanceof RuleError)) console.error(JSON.stringify({ message: "訊息處理失敗", error: String(error) }));
      this.send(ws, { type: "error", message: error instanceof RuleError ? error.message : "系統暫時無法處理，請再試一次" });
    }
  }

  webSocketClose() {
    this.changed();
  }

  webSocketError() {
    this.changed();
  }

  async handle(ws, message) {
    if (message.type === "hello") {
      if (!isVoter(message.voter)) throw new RuleError("連線資料不正確，請重新整理網頁");
      const host = typeof message.hostKey === "string" && (await digest(message.hostKey)) === this.meta?.hostHash;
      if (!this.meta) return;
      ws.serializeAttachment({ voter: message.voter, host }); // 休眠醒來後仍記得這條連線是誰
      this.send(ws, { type: "welcome", host });
      this.send(ws, this.state(host));
      this.sendMine(ws);
      this.changed();
      return;
    }

    const who = ws.deserializeAttachment();
    if (!who) throw new RuleError("連線尚未完成，請重新整理網頁");
    const audience = { vote: this.vote, ask: this.ask, like: this.like };
    const host = {
      "poll.create": this.createPoll, "poll.close": this.closePoll,
      "question.answered": this.markAnswered, "question.hide": this.hideQuestion, "room.end": this.end,
    }; // prettier-ignore
    const pick = (actions) => (Object.hasOwn(actions, message.type) ? actions[message.type] : undefined);
    const action = pick(audience) ?? (who.host ? pick(host) : undefined);
    if (!action) throw new RuleError(pick(host) ? "只有主持人可以這樣做" : "不支援的操作");
    await action.call(this, message, who.voter);
    if (!this.meta) return;
    if (pick(audience)) this.sendMine(ws);
    this.changed();
  }

  // ---- 參加者 ----

  vote({ poll, choice }, voter) {
    const row = this.sql.exec("SELECT options, open FROM polls WHERE id = ?", integer(poll)).toArray()[0];
    if (!row) throw new RuleError("找不到這個投票");
    if (!row.open) throw new RuleError("投票已經結束");
    if (!(integer(choice) in JSON.parse(row.options))) throw new RuleError("沒有這個選項");
    // 主鍵是（投票, 參加者），所以重複投票只會改變選擇，不會多一票
    this.sql.exec(
      "INSERT INTO votes VALUES (?, ?, ?) ON CONFLICT (poll, voter) DO UPDATE SET choice = excluded.choice",
      poll, voter, choice,
    ); // prettier-ignore
  }

  ask({ text: content }, voter) {
    const clean = text(content, "問題", 200);
    const count = this.sql.exec("SELECT COUNT(*) AS n FROM questions").one().n;
    if (count >= MAX_QUESTIONS) throw new RuleError("這個房間的提問已達上限");
    const recent = this.sql.exec("SELECT COUNT(*) AS n FROM questions WHERE voter = ? AND at > ?", voter, Date.now() - 60000).one().n;
    if (recent >= ASKS_PER_MINUTE) throw new RuleError("問得太快了，請等一分鐘再問");
    this.sql.exec("INSERT INTO questions (voter, text, at) VALUES (?, ?, ?)", voter, clean, Date.now());
  }

  /** 再按一次就是取消。 */
  like({ question }, voter) {
    this.question(question);
    const removed = this.sql.exec("DELETE FROM likes WHERE question = ? AND voter = ?", question, voter).rowsWritten;
    if (!removed) this.sql.exec("INSERT INTO likes VALUES (?, ?)", question, voter);
  }

  // ---- 主持人 ----

  createPoll({ question, options: choices }) {
    const title = text(question, "題目", 100);
    const clean = options(choices);
    if (this.sql.exec("SELECT COUNT(*) AS n FROM polls").one().n >= MAX_POLLS) throw new RuleError("投票數量已達上限");
    this.sql.exec("UPDATE polls SET open = 0"); // 一次只進行一個投票
    this.sql.exec("INSERT INTO polls (question, options) VALUES (?, ?)", title, JSON.stringify(clean));
  }

  closePoll({ poll }) {
    this.sql.exec("UPDATE polls SET open = 0 WHERE id = ?", integer(poll));
  }

  markAnswered({ question }) {
    this.question(question);
    this.sql.exec("UPDATE questions SET answered = 1 - answered WHERE id = ?", question);
  }

  hideQuestion({ question }) {
    this.question(question);
    this.sql.exec("UPDATE questions SET hidden = 1 WHERE id = ?", question);
  }

  question(id) {
    if (!this.sql.exec("SELECT 1 FROM questions WHERE id = ? AND hidden = 0", integer(id)).toArray().length) {
      throw new RuleError("找不到這個問題");
    }
  }

  // ---- 傳送畫面資料 ----

  polls() {
    const counts = new Map();
    for (const row of this.sql.exec("SELECT poll, choice, COUNT(*) AS n FROM votes GROUP BY poll, choice")) {
      counts.set(`${row.poll}/${row.choice}`, row.n);
    }
    return this.sql.exec("SELECT * FROM polls ORDER BY id DESC").toArray().map((row) => {
      const choices = JSON.parse(row.options);
      const results = choices.map((_, i) => counts.get(`${row.id}/${i}`) ?? 0);
      return { id: row.id, question: row.question, options: choices, open: Boolean(row.open), total: results.reduce((a, b) => a + b, 0), results };
    }); // prettier-ignore
  }

  /** 所有人共用的資料，不含任何參加者的識別碼。投票進行中，參加者看不到票數分布，才不會跟著別人選。 */
  state(host) {
    const people = this.ctx.getWebSockets().map((ws) => ws.readyState === WebSocket.OPEN && ws.deserializeAttachment());
    const polls = this.polls();
    const questions = this.sql.exec(
      `SELECT id, text, answered, (SELECT COUNT(*) FROM likes WHERE question = q.id) AS likes
       FROM questions q WHERE hidden = 0 ORDER BY answered, likes DESC, id`,
    ).toArray().map((row) => ({ ...row, answered: Boolean(row.answered) })); // prettier-ignore
    return {
      type: "state",
      title: this.meta.title,
      online: new Set(people.filter((who) => who && !who.host).map((who) => who.voter)).size,
      polls: host ? polls : polls.slice(0, 1).map((poll) => (poll.open ? { ...poll, results: null } : poll)),
      questions,
    };
  }

  /** 只傳給本人：自己投了什麼、按過哪些讚。 */
  sendMine(ws) {
    const { voter } = ws.deserializeAttachment();
    const votes = this.sql.exec("SELECT poll, choice FROM votes WHERE voter = ?", voter).toArray();
    const likes = this.sql.exec("SELECT question FROM likes WHERE voter = ?", voter).toArray();
    this.send(ws, { type: "mine", votes: Object.fromEntries(votes.map((row) => [row.poll, row.choice])), likes: likes.map((row) => row.question) });
  }

  changed() {
    this.pending ??= setTimeout(() => {
      this.pending = null;
      if (!this.meta) return;
      const [audience, host] = [JSON.stringify(this.state(false)), JSON.stringify(this.state(true))];
      for (const ws of this.ctx.getWebSockets()) {
        const who = ws.deserializeAttachment();
        if (who) this.send(ws, who.host ? host : audience);
      }
    }, BROADCAST_DELAY);
  }

  send(ws, data) {
    try {
      ws.send(typeof data === "string" ? data : JSON.stringify(data));
    } catch {
      // 對方剛好斷線，重新連上時會拿到完整資料
    }
  }
}

function integer(value) {
  if (!Number.isSafeInteger(value) || value < 0) throw new RuleError("內容格式不正確");
  return value;
}
