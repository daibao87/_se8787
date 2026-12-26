# 校務系統開發說明（給 opencode 等 AI 工具）

Flask 加 SQLite 的校務網站。介面文字與註解用繁體中文，語氣簡潔，錯誤訊息要說明原因與解法。

## 指令

- 執行：`python -m campus`（加 `--reset` 會刪除並重建資料庫，先問過使用者）
- 測試：`python -m unittest discover -s tests`，改完程式一定要跑

## 規則

- 執行時只依賴 Flask，新增套件前先詢問。支援 Python 3.9 以上。
- 業務規則放在 `campus/*.py`，`views/` 只處理請求與顯示。違反規則時丟出 `RuleError`，由 `attempt()` 顯示。
- 先檢查再寫入的操作要包在 `transaction()` 裡。`transaction()` 不能巢狀使用。
- 選課限制只寫在 `enrollment.blocker()`，畫面、加選與排課助手共用。
- 時間一律用 `clock.now()` 與 `clock.stamp()`，不直接用 `datetime.now()`。
- 改動 `schema.sql` 後，要同步修改 `seed.py`，並提醒使用者重建資料庫。
- 不用外部 CDN、字型或行內 style 與 script，CSP 會擋下來。
- 新功能要加測試，並更新 README。

## 不可破壞的安全行為

- SQL 的值一律用 `?` 參數，不可拼接使用者輸入。
- 每個表單都要有 `{{ m.csrf() }}`，會改變資料的路由只接受 POST。
- 每個路由都要有 `@role_required(...)`，並檢查資料屬於目前的使用者。
- 不可把密碼寫入紀錄；`instance/` 內的資料庫與金鑰不可提交。
- 不使用真實學校的名稱、校徽或登入頁外觀，示範資料不可使用真實個資。
