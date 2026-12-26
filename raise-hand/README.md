# 舉手

課堂即時互動網站。老師開房間並投影代碼，學生用手機掃描就能投票、匿名提問，畫面即時更新，不用註冊或安裝 App。

線上網址：https://raise-hand.dai87.workers.dev

![老師的投影畫面](docs/host.png)

![學生的手機畫面](docs/phone.png)

整個網站架在 Cloudflare 上，沒有自己的伺服器，免費方案就能執行。

## 功能

- **投票**：進行中只顯示作答人數，結束後才公布結果，避免大家跟著別人選。結束前可以改選。
- **匿名提問**：可以按「我也想問」，問題依人數排序。連老師也看不到是誰問的。
- **老師**：常用題目一鍵套用、標示已回答、移除不當提問、下載 CSV 紀錄。
- 斷線會自動重新連線，並記得原本的選擇。
- 房間 7 天後自動刪除，也可以手動結束。

## 部署到 Cloudflare

需要 [Cloudflare 帳號](https://dash.cloudflare.com/sign-up)（免費）與 Node.js 22.19 以上。

```bash
npm install
npx wrangler login      # 第一次才需要，會打開瀏覽器授權
npx wrangler deploy
```

完成後會顯示網址，例如 `https://raise-hand.<你的子網域>.workers.dev`。不需要另外建立資料庫，也沒有金鑰要設定。

之後改了程式，只要再執行一次 `npx wrangler deploy`。

| 想做什麼 | 指令 |
|---|---|
| 查看線上的即時紀錄 | `npx wrangler tail` |
| 退回上一版 | `npx wrangler rollback` |
| 查看部署紀錄 | `npx wrangler deployments list` |
| 下架整個網站（會刪除所有房間） | `npx wrangler delete` |

## 本機開發與測試

```bash
npm run dev      # 打開 http://localhost:8787
npm test
```

測試會用 `wrangler dev` 啟動和線上相同的執行環境，再透過 HTTP 與 WebSocket 操作，包含 60 人同時投票。

也可以直接測試線上的網站：

```bash
TARGET=https://raise-hand.<你的子網域>.workers.dev npm test
```

## 架構

```
瀏覽器 ──▶ Cloudflare 離使用者最近的節點
             │
             ├─ 網頁檔案 ──▶ 靜態檔案（public/），直接回傳，不執行程式
             │
             └─ /api/* ──▶ Worker（src/worker.js）
                             │  依房間代碼轉送
                             ▼
                           Durable Object（src/room.js）
                           一個房間一個，內含 WebSocket 連線與 SQLite 資料庫
```

| 用到的服務 | 用途 |
|---|---|
| Workers Static Assets | 網頁、樣式與圖示 |
| Workers | 開房間、產生 QR code、把連線轉給對應的房間 |
| Durable Objects | 每個房間的即時連線與資料 |

### 為什麼用 Durable Objects

一般的 Worker 沒有記憶，兩個學生的連線可能由不同地方的 Worker 處理，彼此不知道對方存在。Durable Object 保證**同一個代碼在全世界只有一個實例**，所有人都連到同一個地方，所以：

- 老師出題時，能直接通知這個房間的每一條連線。
- 訊息依序處理，60 人同時投票也不會少算。
- 每個房間各自獨立，一個房間很忙不會影響其他房間。

### 節省免費額度的做法

- **WebSocket 休眠**：沒人說話時房間會休眠，但連線不會斷。連線身分存在 `serializeAttachment()`，醒來後仍認得每個人。
- **合併更新**：很多人同時投票時，每 0.15 秒才通知一次。
- **靜態檔案不經過 Worker**：`run_worker_first` 只設定 `/api/*`。

## 踩過的坑

**免費方案可以用 Durable Objects，但設定要寫對。** 較早的資料會說一定要付費，但 Cloudflare 從 2025 年 4 月起開放免費方案使用 SQLite 版本。`wrangler.jsonc` 要寫：

```jsonc
"migrations": [{ "tag": "v1", "new_sqlite_classes": ["Room"] }]
```

很多範例寫的 `new_classes` 是舊版，只有付費方案能用。

來源：[Durable Objects 更新紀錄](https://developers.cloudflare.com/durable-objects/release-notes/)、[價格與額度](https://developers.cloudflare.com/durable-objects/platform/pricing/)

## 安全設計

- 開房間時，瀏覽器會拿到一把主持人金鑰；伺服器只保存雜湊值。每個主持人操作都在伺服器檢查權限。
- 只接受從本站網頁發出的 WebSocket 連線，避免其他網站冒用。
- 使用者輸入一律當成純文字顯示，並設定 Content-Security-Policy。
- 每人每分鐘最多問 5 題，每個房間最多 300 條連線。

## 限制

- 沒有登入，所以換一個瀏覽器就能再投一票。適合了解課堂狀況，不適合正式選舉或計分。
- 主持人金鑰存在老師的瀏覽器。清除瀏覽資料或換電腦後，就不能再管理那個房間。
- 開房間沒有限制次數。如果網址公開後被濫用，可以在 Cloudflare 後台加上 Rate Limiting 規則。

## 參考資料

- [ccc-cloudflare/test-apps](https://github.com/ccc-cloudflare/test-apps/)
- [用 Cloudflare 架設網站：從零開發到全球上線](https://github.com/cccbook/cccbook2026/blob/main/%E9%9B%BB%E8%85%A6/%E7%B6%B2%E7%AB%99%E8%A8%AD%E8%A8%88/%E7%94%A8Cloudflare%E6%9E%B6%E8%A8%AD%E7%B6%B2%E7%AB%99/README.md)
