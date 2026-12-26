# mycurl

用 Python 從 socket 開始實作的類 curl 命令列工具。HTTP/1.1、chunked、cookie、multipart、proxy 都是自己寫的，沒有使用 `http.client` 或 `requests`，也不需要安裝任何套件。

## 執行

需要 Python 3.9 以上，在專案資料夾內：

```bash
python -m mycurl https://example.com
```

想直接輸入 `mycurl` 的話，先執行 `pip install .`。

## 範例

```bash
python -m mycurl -i https://example.com                       # 顯示回應標頭
python -m mycurl -v -L http://github.com                      # 看連線過程並跟隨轉址
python -m mycurl -d "name=amy" -d "age=20" https://httpbin.org/post
python -m mycurl --json '{"name":"amy"}' https://httpbin.org/post
python -m mycurl -F "file=@photo.jpg" https://httpbin.org/post
python -m mycurl -u user:pass https://httpbin.org/basic-auth/user/pass
python -m mycurl -c jar.txt -b jar.txt -L https://httpbin.org/cookies/set/a/1
python -m mycurl -O -C - https://example.com/big.zip          # 續傳
python -m mycurl -s -o out.html -w "%{http_code} %{time_total}s\n" https://example.com
```

Windows 的 cmd 不認得單引號，JSON 要寫成 `--json "{\"name\":\"amy\"}"`。

## 功能

| 類別 | 選項 |
|---|---|
| 請求 | `-X` `-H` `-I` `-A` `-e` `-r` `-G` `--compressed` |
| 傳送資料 | `-d` `--data-raw` `--data-binary` `--data-urlencode` `--json` `-F` `--form-string` `-T` |
| 輸出 | `-o` `-O` `-C` `-i` `-D` `-w` `-v` `-s` `-S` `-f` `--fail-with-body` |
| 轉址 | `-L` `--max-redirs` |
| 認證與 Cookie | `-u` `--oauth2-bearer` `-b` `-c` |
| 連線 | `-k` `--cacert` `-x` `--noproxy` `--resolve` `-4` `-6` `--connect-timeout` `-m` `--retry` `--retry-delay` |

完整說明用 `python -m mycurl --help`。結束代碼與 curl 相同，例如 6 是找不到主機、7 是無法連線、22 是 `-f` 遇到 HTTP 錯誤、28 是逾時、60 是憑證問題。

## 程式架構

```
cli.py         進入點：選項轉成請求、逐一處理 URL、重試
 ├ options.py  選項表與解析
 ├ body.py     -d、-F、-T 的請求本體
 └ transfer.py 一次傳輸：連線 → 送請求 → 轉址 → 輸出
    ├ url.py         URL 解析與轉址路徑
    ├ connection.py  DNS、TCP、TLS、proxy、逾時
    ├ http1.py       HTTP/1.1 格式、chunked、解壓縮
    ├ cookies.py     cookie 規則與 Netscape 檔案格式
    └ output.py      檔案、進度、-w
```

想了解 HTTP 怎麼運作，可以從 `transfer.py` 的 `run()` 開始讀，並對照 `-v` 的輸出。

## 測試

```bash
python -m unittest discover -s tests
```

測試會在本機啟動伺服器，不需要網路。TLS 測試需要 `openssl` 指令，沒有的話會自動略過。

## 用 opencode 繼續開發

`opencode.json` 已把模型設為 Big Pickle（`opencode/big-pickle`），`AGENTS.md` 是給 AI 的專案規則。在專案資料夾執行 `opencode` 就會套用。可以試試這樣下指令：

> 新增 `--create-dirs` 選項，行為和 curl 一樣，並補上測試與 README。

Big Pickle 免費期間收集的資料可能用於改進模型，不要貼入密碼、token 或機密內容。

## 與 curl 的差異

沒有做的：

- HTTP/2、HTTP/3，以及 FTP 等 http/https 以外的協定
- 連線重複使用，每個請求都會開新連線
- `brotli`、`zstd` 解壓縮，Digest 等 Basic/Bearer 以外的認證，HTTPS 或 SOCKS proxy
- URL 萬用字元（`[1-10]`、`{a,b}`），會當成一般文字
- cookie 沒有比對 Public Suffix List，不會擋下 `Domain=com.tw` 這類範圍過大的設定

刻意不同的：

- 轉址到不同來源時，`-b` 字串與自訂的 `Host` 也不會送出
- URL 中的空白與中文會自動編碼
- 重試時不輸出前幾次失敗的內容
- `-T -` 會先讀完標準輸入再送出
