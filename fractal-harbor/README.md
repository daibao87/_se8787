# 碎形碼頭：Docker 微服務展示

一張碎形圖拆成 64 塊，由多個 Docker 容器分工計算。網頁會即時標出每一塊是哪個容器算的，所以能直接看到 Docker 的三個特性：**加開容器會變快、砍掉容器還是會完成、重建容器資料還在**。

![網頁畫面](docs/screen.png)

- [第一部分：系統說明](#第一部分系統說明)
- [第二部分：Docker 學習紀錄](#第二部分docker-學習紀錄)

---

# 第一部分：系統說明

## 執行

需要 [Docker Desktop](https://www.docker.com/products/docker-desktop/)，或 Linux 上的 Docker Engine 加 Compose 外掛。

```bash
docker compose up -d --build
```

用瀏覽器打開 <http://localhost:8080>。第一次要下載映像檔並編譯 Rust，需要幾分鐘。

```bash
docker compose ps         # 查看狀態
docker compose logs -f    # 查看紀錄，按 Ctrl+C 離開
docker compose down       # 停止，保留資料
docker compose down -v    # 停止，並刪除資料庫的資料
```

如果 8080 被占用，把 `.env.example` 複製成 `.env`，修改裡面的 `WEB_PORT`。

## 架構

```
            ┌───────── edge 網路 ─────────┐
                              ┌───────────── data 網路（不能連外網）─────────────┐
瀏覽器 ──8080──▶ nginx ──/api/───▶ api（Node.js）────▶ db（PostgreSQL）◀──── worker（Rust）× N
                  │                                      ▲
                  └──/stats/─▶ stats（Python）───────────┘
```

| 服務 | 映像檔 | 工作 |
|---|---|---|
| `nginx` | `nginx:1.30-alpine` | 唯一對外的入口：提供網頁，並當反向代理 |
| `api` | `node:24-alpine` | 接收畫圖工作，切成 64 塊寫進資料庫 |
| `worker` | `rust:1-slim-bookworm` 編譯，`debian:bookworm-slim` 執行 | 領取圖塊、計算、寫回結果，可以加開 |
| `stats` | `python:3.13-slim` | 統計每個容器的產量與加速倍率 |
| `db` | `postgres:17-alpine` | 儲存資料，同時當作工作佇列 |

**一張圖的流程**

1. 網頁送出 `POST /api/renders`，nginx 轉給 `api`。
2. `api` 在資料庫寫入 64 筆待辦圖塊。
3. 每個 `worker` 各自領取一塊，算完寫回，再領下一塊。
4. 網頁持續詢問進度，把完成的圖塊畫出來，並依容器上色。

`worker` 之間不需要互相聯絡。領取時使用 PostgreSQL 的 `FOR UPDATE SKIP LOCKED`，所以不會重複領到同一塊，也不會互相等待。

## 檔案

```
docker-compose.yml        五個服務、兩個網路、一個 volume
.env.example              可修改的設定
smoke-test.sh             啟動整套系統並實際畫一張圖
db/init.sql               資料表
nginx/                    Dockerfile、default.conf（反向代理）、html/（網頁）
api/                      Dockerfile、server.js
stats/                    Dockerfile、app.py
worker/                   Dockerfile（多階段建置）、src/main.rs
```

## 測試

```bash
sh smoke-test.sh
```

GitHub Actions 會在每次 push 時執行同一支測試。

---

# 第二部分：Docker 學習紀錄

## 核心觀念

| 名詞 | 意思 | 在這個專案的例子 |
|---|---|---|
| 映像檔（image） | 唯讀的範本 | `fractal-harbor-worker` |
| 容器（container） | 映像檔執行起來的實體 | 同一個 `worker` 映像檔可以開出 4 個容器 |
| Dockerfile | 製作映像檔的步驟 | `api/Dockerfile` |
| Compose | 用一個檔案管理多個容器 | `docker-compose.yml` |
| Volume | 獨立於容器之外的儲存空間 | `pgdata` |
| Network | 容器之間的虛擬網路 | `edge`、`data` |

容器和虛擬機的差別：虛擬機有自己的作業系統核心，容器共用主機的核心，只隔離行程、檔案與網路，所以啟動快、占用少。

## 常用指令

| 目的 | 指令 |
|---|---|
| 建置並啟動 | `docker compose up -d --build` |
| 查看容器 | `docker compose ps`、`docker ps -a` |
| 查看紀錄 | `docker compose logs -f worker` |
| 進入容器 | `docker compose exec api sh` |
| 查看資源用量 | `docker stats` |
| 查看映像檔 | `docker images`、`docker history <映像檔>` |
| 加開容器 | `docker compose up -d --scale worker=4` |
| 進入資料庫 | `docker compose exec db psql -U harbor` |
| 清除沒在用的東西 | `docker system prune` |

## 實驗

以下結果在 2 核心的 Linux 上測得，精細度選「20,000 次」。每台電腦的秒數會不同。

### 實驗 1：加開容器會變快嗎

```bash
docker compose up -d --scale worker=4
```

| worker 數量 | 等待時間 | 加速 |
|---|---|---|
| 1 | 13.1 秒 | 1.0 倍 |
| 4 | 3.7 秒 | 3.6 倍 |

**學到的**：程式一行都沒改，只改容器數量就變快。前提是工作可以拆開，而且容器本身不保存狀態。

每個 worker 都用 `cpus: 0.5` 限制為半顆 CPU，所以 2 核心的電腦最多大約 4 個就到頂，再加開也不會更快。

### 實驗 2：畫到一半砍掉一個容器

```bash
docker kill <容器ID>
```

圖還是畫完了，總共 9.6 秒。被砍掉的容器手上那一塊，過了 8 秒沒有交件，就由別的容器重做，網頁上會標示「重做」。

**學到的**

- 容器隨時可能消失，程式要假設「做到一半會中斷」。
- `docker kill` 之後容器**不會**自動重啟，因為 Docker 認為這是人為停止。如果是程式自己當掉，`restart: unless-stopped` 才會把它重新啟動。

### 實驗 3：刪除所有容器，資料還在嗎

```bash
docker compose down
docker compose up -d
```

重新整理網頁，之前的圖還在。改用 `docker compose down -v` 就會全部消失。

**學到的**：容器裡的檔案會跟著容器一起刪除，重要的資料要放在 volume。

### 實驗 4：誰連得到資料庫

```bash
docker compose exec nginx getent hosts db      # 查不到，因為不在同一個網路
docker compose exec worker getent hosts db     # 查得到
```

| 從哪裡 | 能連到 db 嗎 |
|---|---|
| `worker`、`api`、`stats` | 可以 |
| `nginx` | 不行 |
| 自己的電腦 | 不行，因為沒有寫 `ports` |

**學到的**：在同一個網路裡，服務名稱就是主機名稱。`data` 網路加上 `internal: true` 之後，裡面的容器也連不到外網。

### 實驗 5：改程式一定要重建嗎

```bash
docker compose watch
```

修改 `nginx/html/index.html` 後存檔，重新整理網頁就看到變更，不必重建映像檔。`api` 和 `stats` 則會自動同步並重新啟動。

## 容易踩到的問題

| 問題 | 原因 | 這個專案的處理 |
|---|---|---|
| 容器裡連 `localhost` 連不到資料庫 | `localhost` 指的是容器自己 | 改用服務名稱 `db` |
| 程式啟動時資料庫還沒準備好 | `depends_on` 預設只等容器啟動 | `db` 加上 `healthcheck`，其他服務等到 `service_healthy` |
| 資料庫還在初始化就被判定就緒 | 初始化時會先啟動一個只聽 socket 的暫時伺服器 | `pg_isready` 加上 `-h 127.0.0.1` |
| 重建 `api` 後 nginx 一直 502 | nginx 只在啟動時查一次 IP，容器重建後 IP 可能改變 | 指定 `resolver 127.0.0.11`，並用變數設定目標 |
| 改了 `init.sql` 沒有作用 | 只有資料庫第一次建立時才會執行 | 執行 `docker compose down -v` 重來（會刪除資料） |
| 停止容器要等 10 秒 | 有些程式當 1 號行程時不會處理停止訊號 | 加上 `init: true` |
| 改一行程式就重裝所有套件 | 前面的步驟有變動，後面的快取就失效 | 先複製套件清單並安裝，最後才複製程式 |

## Dockerfile 的三個重點

**1. 依變動頻率排列步驟**（`api/Dockerfile`）

```dockerfile
COPY package.json package-lock.json ./
RUN npm ci --omit=dev      # 套件清單沒變就用快取
COPY server.js ./          # 最常改的放最後
```

**2. 多階段建置**（`worker/Dockerfile`）

第一階段用完整的 Rust 工具編譯，第二階段只複製執行檔。最後的映像檔沒有編譯器和原始碼，體積小，能被攻擊的地方也少。

```dockerfile
FROM rust:1-slim-bookworm AS build
...
FROM debian:bookworm-slim
COPY --from=build /src/target/release/worker /usr/local/bin/worker
```

**3. 不用 root 執行**

`api`、`stats`、`worker` 都用 `USER` 換成一般使用者。可以這樣確認：

```bash
docker compose exec api id -un      # node
```

## 限制

- 這是本機展示用的系統，沒有登入功能，所以只允許本機連線。
- 資料庫密碼有預設值，正式使用時要在 `.env` 改掉，並加上 HTTPS。
- `--scale` 只能在同一台電腦加開。要跨多台電腦，需要 Kubernetes 之類的工具。

## 參考資料

- [教材：03-tool/03-docker](https://github.com/ccc115a/se/tree/main/03-tool/03-docker)
- [Docker 官方文件](https://docs.docker.com/)
