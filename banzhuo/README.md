# 辦桌分帳

聚餐或出遊時記下誰先付了多少，最後告訴你誰該給誰多少錢。把網址傳給朋友，大家都能一起記，不用註冊。

![畫面](docs/screen.png)

伺服器用 Rust（axum + SQLite），網頁用原生 JavaScript。這個專案的重點是三種測試：

| 測試 | 工具 | 測什麼 | 數量 | 時間 |
|---|---|---|---|---|
| 單元測試 | `cargo test` | Rust 的計算規則、輸入檢查、資料存取 | 19 | 不到 1 秒 |
| 系統測試（Web API） | Node.js 內建的 `node:test` | 啟動真正的伺服器，只用 HTTP 操作 | 27 | 約 1 秒 |
| e2e 測試 | Playwright 無頭瀏覽器 | 像使用者一樣點擊與輸入 | 24 | 約 20 秒 |

e2e 是 12 個情境，各在電腦與手機尺寸跑一次。時間不含編譯。

## 執行

需要 [Rust](https://rustup.rs) 1.85 以上，以及 Node.js 20 以上（只有測試會用到）。

```bash
cargo run --release
```

用瀏覽器打開 <http://127.0.0.1:3000>。資料存在目前資料夾的 `banzhuo.db`。

可以用環境變數修改 `HOST`、`PORT` 與 `DATABASE`。

## 測試

第一次先安裝測試工具：

```bash
npm install
npx playwright install chromium
```

```bash
npm test              # 三種都跑

npm run test:unit     # 1. 單元測試
npm run test:api      # 2. Web API 測試
npm run test:e2e      # 3. e2e 測試
```

e2e 測試的其他執行方式：

```bash
npx playwright test --headed     # 看著瀏覽器操作
npx playwright test --ui         # 用介面逐步檢查
```

如果不想下載 Chromium，可以改用電腦上的 Chrome：先設定環境變數 `PW_CHANNEL=chrome`。

每次 push，GitHub Actions 會自動跑完三種測試。

## 三種測試怎麼分工

```
       ╱ e2e ╲            慢、最接近使用者：確認整個流程能走完
     ╱ Web API ╲          確認 HTTP 介面、錯誤處理、資料保存
   ╱  單元測試   ╲        快、數量多：確認計算規則的每個邊界
```

### 1. 單元測試：`src/split.rs`、`src/rules.rs`、`src/store.rs`

測試寫在各檔案最後的 `mod tests`。除了一般例子，也用 5,000 組隨機資料檢查**不管怎麼分都必須成立的規則**：

- 每個人的金額加起來一定等於總額，不會多或少一塊錢。
- 每個人的金額和精確值相差不到 1 元。
- 照著建議還款後，所有人的餘額都是 0。

亂數種子是固定的，所以測試失敗時可以重現。

### 2. Web API 測試：`tests/api/tables.test.js`

啟動真正的伺服器程式，只透過 HTTP 操作，不碰內部程式。重點是單元測試測不到的部分：

- 狀態碼與錯誤訊息，例如金額是 0、內容不是 JSON、內容太大
- 10 個人同時按下「已付清」，只會成功一次
- 30 筆帳同時送出，一筆都不會漏
- 伺服器重新啟動後，資料還在

### 3. e2e 測試：`tests/e2e/app.spec.js`

用無頭瀏覽器操作網頁，並用畫面上看得到的文字尋找元素，例如 `getByRole("button", { name: "記下來" })`，所以改樣式不會弄壞測試。重點是只有在瀏覽器裡才會發生的事：

- 從開桌、記帳到結清的完整流程
- 兩個瀏覽器打開同一個網址，能看到彼此記的帳
- 斷線時顯示原因，內容不會消失，恢復後可以重送
- 連點按鈕只會記一筆
- 名字裡的 HTML 只會顯示成文字

## 測試真的有用嗎

測試全部通過，也可能只是測試寫得太鬆。所以我們故意在程式裡放入 12 個錯誤，看哪些測試會失敗：

| 故意放入的錯誤 | 單元 | API | e2e |
|---|:---:|:---:|:---:|
| 除不盡的零頭沒有分出去 | ✔ | ✔ | |
| 零頭總是由同一個人付 | ✔ | ✔ | |
| 分零頭時不看小數大小 | ✔ | | |
| 沒有先配對相同金額，轉帳次數變多 | ✔ | | |
| 可以刪除別桌的帳 | ✔ | ✔ | |
| 同一筆還款可以重複記 | ✔ | ✔ | |
| 錯誤時回傳 200 | | ✔ | ✔ |
| 重新啟動後資料消失 | | ✔ | |
| 少了保護網址的標頭 | | ✔ | |
| 網頁沒有防止連點 | | | ✔ |
| 網頁把名字當成 HTML | | | ✔ |
| 網頁把還款方向寫反 | | | ✔ |

✔ 代表有抓到。12 個都至少被一種測試抓到，而且沒有任何一種測試能單獨抓到全部，這就是三種都要做的原因。

## Web API

| 方法 | 網址 | 用途 |
|---|---|---|
| POST | `/api/tables` | 開桌：`{ name, members: [名字] }` |
| GET | `/api/tables/{id}` | 讀取整桌：成員餘額、帳目、還款建議 |
| POST | `/api/tables/{id}/members` | 加入成員：`{ name }` |
| POST | `/api/tables/{id}/expenses` | 記一筆：`{ title, amount, payer, weights: { 成員編號: 份數 } }` |
| POST | `/api/tables/{id}/payments` | 記錄還款：`{ from, to, amount }` |
| DELETE | `/api/tables/{id}/entries/{entry}` | 刪除一筆帳 |
| GET | `/api/health` | 健康檢查 |

除了健康檢查，成功時都回傳更新後的整桌資料。失敗時回傳 `{ error: 原因 }`。

## 程式架構

```
src/split.rs    分帳與還款的計算，不碰資料庫與網路
src/rules.rs    輸入檢查
src/store.rs    資料存取（SQLite）
src/api.rs      Web API 與網頁檔案
src/main.rs     啟動伺服器
web/            網頁，編譯時會包進執行檔
tests/server.js 啟動測試用的伺服器
tests/api/      Web API 測試
tests/e2e/      e2e 測試
```

## 限制

- 知道網址的人都能查看與修改，請只傳給同桌的朋友。
- 金額只支援整數的新台幣。
- 還款建議的次數最多是人數減 1，但不保證是理論上最少的次數。
