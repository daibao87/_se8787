# mycurl 開發說明（給 opencode 等 AI 工具）

這是用 Python 標準函式庫從 socket 開始實作的 curl。使用者介面文字與註解用繁體中文，錯誤訊息用英文並比照 curl。

## 指令

- 執行：`python -m mycurl <url>`
- 測試：`python -m unittest discover -s tests`（不需要網路，改完程式一定要跑）

## 規則

- 執行時不加第三方套件，也不用 `http.client`、`urllib.request`、`requests`。自己實作 HTTP 是這個專案的目的。
- 支援 Python 3.9 以上。
- 行為有疑問時以真正的 curl 為準；刻意不同的地方記在 README 的「與 curl 的差異」。
- 錯誤一律丟出 `CurlError(代碼, 訊息)`，代碼定義在 `errors.py`，數值與 curl 相同。
- 回應內容寫到 stdout，其他訊息（-v、進度、錯誤）寫到 stderr。
- 大檔案要串流處理，不可整個讀進記憶體。
- 新功能要在 `tests/test_mycurl.py` 加端對端測試；需要異常回應時用 `RawServer`。

## 不可破壞的安全行為

- 轉址到不同來源（協定、主機、連接埠任一不同）時，不可送出認證資訊與使用者指定的 cookie。
- 轉址只能到 http 與 https。
- 標頭名稱與內容不可含換行字元。
- 預設驗證 TLS 憑證與主機名稱，只有 `-k` 可以關閉。
- `-C` 續傳遇到不符預期的回應時，不可更動既有檔案。

## 新增一個選項的步驟

1. 在 `options.py` 的 `OPTIONS` 加一列，說明文字與解析會自動產生。
2. 影響請求內容的，改 `cli.py` 的 `build_request`；影響傳輸過程的，改 `transfer.py`。
3. 加測試，並更新 README 的功能表。
