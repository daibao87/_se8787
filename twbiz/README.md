# twbiz

台灣商務表單小工具，同一組功能的三個版本：

| 資料夾 | 發布到 | 安裝 |
| --- | --- | --- |
| `python/` | PyPI | `pip install twbiz` |
| `node/` | npm 或 JSR | `npm install twbiz` |
| `rust/` | crates.io | `cargo add twbiz` |

功能：統一編號驗證、民國日期轉換、國字大寫金額。用法見各資料夾的 README。

三個版本的測試共用同一份 `vectors.tsv`（各資料夾的 `tests/` 或 `test/` 內各有一份）。改規則時三份要一起改。

## 發布前

- 名稱先搶先得。如果 `twbiz` 已被用掉，要改各版本設定檔裡的 `name`；Python 與 Rust 的程式和測試也有用到 `twbiz` 這個模組名稱。
- 版本發布後不能用同一個版本號覆蓋。要修正就把版本號加一（例如 `0.1.1`）再發布。
- 權杖（token）只貼在終端機的提示裡，不要寫進檔案或 commit。

## PyPI

1. 登入 <https://pypi.org>，開啟兩階段驗證。
2. 到 <https://pypi.org/manage/account/token/> 建立 token。第一次發布時專案還不存在，範圍要選整個帳號；發布成功後可換成只限這個專案的 token。
3. 執行：

```sh
cd python
python -m pip install --upgrade build twine
python -m build
python -m twine upload dist/*
```

提示 `API token` 時貼上 token（包含開頭的 `pypi-`）。

## npm

需要在 npm 帳號開啟兩階段驗證。

```sh
cd node
npm install
npm login
npm publish
```

`npm publish` 會先自動編譯並跑測試，再要求兩階段驗證。

如果 npm 說名稱與現有套件太相似，把 `package.json` 的 `name` 改成 `@你的帳號/twbiz`，再執行 `npm publish --access public`。測試檔的 `from "twbiz"` 也要一起改。

## JSR（npm 發不出去時）

不需要安裝 Deno，用 Node.js 就能發布。

1. 到 <https://jsr.io/new> 建立 scope 和名為 `twbiz` 的套件。
2. 把 `node/jsr.json` 的 `@your-scope/twbiz` 改成你的 scope。
3. 執行：

```sh
cd node
npx jsr publish --dry-run
npx jsr publish
```

第二個指令會開瀏覽器讓你登入並核准。

## crates.io

1. 用 GitHub 帳號登入 <https://crates.io>，到 <https://crates.io/settings/profile> 驗證 email。
2. 到 <https://crates.io/settings/tokens> 建立 token，權限勾 `publish-new`（發布新套件）和 `publish-update`（之後發布新版本）。
3. 執行：

```sh
cd rust
cargo login
cargo publish --dry-run
cargo publish
```

如果資料夾在 git repo 裡，要先 commit，`cargo publish` 和 `npx jsr publish` 才會放行。
