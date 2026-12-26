# 分支、合併、fork、pull request 是怎麼做出來的

這份文件以兩個實際的 repo 為例，說明四個動作各用了什麼指令，或在 GitHub 上按了什麼。

| 角色 | 網址 | 說明 |
|---|---|---|
| 母專案 | [se-test-examples/git-examples](https://github.com/se-test-examples/git-examples/commits/main/) | 大家共用的正式版本 |
| 母專案的分支 | [developGitBranch](https://github.com/se-test-examples/git-examples/commits/developGitBranch) | 在母專案裡開的分支 |
| 子專案 | [ccckmit/git-examples](https://github.com/ccckmit/git-examples/commits/main/) | 從母專案 fork 出來的副本 |

**採用的流程是 GitHub flow，跨帳號協作的部分使用 fork + pull request。** 理由見[這是哪一種 git 流程](#這是哪一種-git-流程)。

## 先看結果

在母專案執行 `git log --graph --all`，整理後是這樣：

```
*   0810c21  Merge pull request #1 from ccckmit/main    ← 4. pull request 被合併（main）
|\
| * 81314c1  add ccckmitFork.md                         ← 3. 在 fork 裡的提交
|/
* 0a6446a    add gitBranch.md                           ← 1. 分支上的提交（developGitBranch），2. 合併後 main 也指到這裡
* 246dfa1    Initial commit                             ← 在 GitHub 網頁建立 repo
```

| 時間（2026-10-02） | 提交 | 發生了什麼 | 在哪裡做 |
|---|---|---|---|
| 09:31 | `246dfa1` | 建立母專案，含 README、LICENSE、.gitignore | GitHub 網頁 |
| 09:54 | `0a6446a` | 在分支新增 `gitBranch.md`，再合併回 `main` | 本機 |
| 10:16 | `81314c1` | fork 之後新增 `ccckmitFork.md` | 本機 |
| 10:18 | `0810c21` | 合併 pull request #1 | GitHub 網頁 |

> Git 只記錄結果，不記錄當時輸入的指令。以下指令是依提交紀錄推回來的，並在本機重做過，得到的歷史圖形狀相同。GitHub 網頁上的按鈕則以一般操作方式說明。

## 事前觀念：檔案會經過四個地方

```
工作區  ──git add──▶  暫存區  ──git commit──▶  本地儲存庫  ──git push──▶  遠端儲存庫（GitHub）
  ▲                                                │  ▲                        │
  └──────────────git switch、git merge─────────────┘  └───────git fetch────────┘
```

`git pull` 等於 `git fetch` 加 `git merge`。所以 commit 之後別人還看不到，要 push 才會出現在 GitHub 上。

## 1. 分支（branch）

**目的**：在不影響 `main` 的情況下修改。

```bash
git clone https://github.com/se-test-examples/git-examples.git
cd git-examples

git switch -c developGitBranch        # 建立分支並切換過去（舊寫法：git checkout -b）

# 用編輯器新增 gitBranch.md
git add gitBranch.md
git commit -m "add gitBranch.md"

git push -u origin developGitBranch   # 把分支推上 GitHub
```

`-u` 會記住對應的遠端分支，之後在這個分支只要打 `git push`。

**結果**：產生提交 `0a6446a`，GitHub 的分支選單多出 `developGitBranch`。

## 2. 合併（merge）

**目的**：把分支上的成果放回 `main`。

```bash
git switch main
git merge developGitBranch
git push origin main
```

**結果**：`main` 和 `developGitBranch` 指向同一個提交 `0a6446a`，而且**沒有產生新的合併提交**。

這叫做**快轉合併（fast-forward）**。因為開分支之後 `main` 沒有任何新提交，Git 只要把 `main` 往前移就好：

```
合併前                                合併後
246dfa1 ── 0a6446a                    246dfa1 ── 0a6446a
   ▲          ▲                                     ▲
  main   developGitBranch                 main、developGitBranch
```

如果希望歷史留下「這裡合併過」的節點，要改用：

```bash
git merge --no-ff developGitBranch
```

## 3. Fork

**目的**：沒有母專案的寫入權限時，先複製一份到自己的帳號，在自己的副本修改。

fork 是 GitHub 的功能，不是 Git 指令。

**在 GitHub 網頁操作**

1. 打開[母專案](https://github.com/se-test-examples/git-examples)，按右上角的 **Fork**。
2. Owner 選自己的帳號，按 **Create fork**。
3. 完成後會得到 `https://github.com/ccckmit/git-examples`。

**接著在本機修改**

```bash
git clone https://github.com/ccckmit/git-examples.git   # 注意是自己的 fork
cd git-examples
git remote add upstream https://github.com/se-test-examples/git-examples.git

# 用編輯器新增 ccckmitFork.md
git add ccckmitFork.md
git commit -m "add ccckmitFork.md"
git push origin main                                    # 推到自己的 fork
```

| 遠端名稱 | 指向 | 用途 |
|---|---|---|
| `origin` | 自己的 fork | 推送自己的修改 |
| `upstream` | 母專案 | 取得母專案的更新 |

**結果**：產生提交 `81314c1`。這時它只在子專案，母專案還沒有。

## 4. Pull request（PR）

**目的**：請母專案的管理者檢查並接受你的修改。PR 同樣是 GitHub 的功能。

**發出 PR（子專案的人）**

1. 打開自己的 fork，按 **Contribute**，再按 **Open pull request**。
2. 確認方向是從子專案到母專案：

   ```
   base repository: se-test-examples/git-examples  base: main
        ◀── head repository: ccckmit/git-examples  compare: main
   ```

3. 填寫標題與說明，按 **Create pull request**。

**接受 PR（母專案的管理者）**

1. 打開 [PR #1](https://github.com/se-test-examples/git-examples/pull/1)，在 **Files changed** 檢查內容。
2. 按 **Merge pull request**，再按 **Confirm merge**。

**結果**：母專案的 `main` 產生合併提交 `0810c21`，訊息是 GitHub 自動寫的 `Merge pull request #1 from ccckmit/main`。

### 為什麼這次有合併提交，第 2 步卻沒有

| | 第 2 步：本機 `git merge` | 第 4 步：GitHub 合併 PR |
|---|---|---|
| 方式 | 能快轉就快轉 | 一律建立合併提交，相當於 `--no-ff` |
| 新的合併提交 | 沒有 | 有，`0810c21` |
| 從歷史看得出合併過嗎 | 看不出來 | 看得出來，也知道是哪個 PR |

GitHub 的合併按鈕還可以選 **Squash and merge**（壓成一個提交）與 **Rebase and merge**（不留合併節點）。這裡用的是預設的 **Create a merge commit**。

### 合併之後：同步 fork

PR 合併後，母專案比子專案多一個提交 `0810c21`。在 fork 頁面按 **Sync fork** 就能更新，或使用指令：

```bash
git switch main
git fetch upstream
git merge upstream/main
git push origin main
```

## 用 GitHub CLI 完成第 3、4 步

不想開網頁的話，可以改用 `gh`：

```bash
gh repo fork se-test-examples/git-examples --clone    # fork 並 clone，自動設定 upstream
cd git-examples
# 修改、add、commit，然後 git push origin main

# 把 <帳號> 換成自己的 GitHub 帳號
gh pr create --repo se-test-examples/git-examples \
  --base main --head <帳號>:main \
  --title "add ccckmitFork.md" --body "說明修改了什麼"

# 以下由母專案的管理者執行
gh pr merge 1 --repo se-test-examples/git-examples --merge
```

## 這是哪一種 git 流程

**GitHub flow。** 常見的三種流程比較如下：

| 流程 | 長期分支 | 適合 | 這個例子符合嗎 |
|---|---|---|---|
| Git flow | `master` 與 `develop` 兩個 | 定期發布版本的軟體 | 否 |
| **GitHub flow** | 只有 `main` 一個 | 持續發布的專案 | **是** |
| GitLab flow | `main` 加上環境分支或版本分支 | 有測試、預備、正式等多個環境 | 否 |

判斷依據：

- 長期分支只有 `main`，修改完成後都回到 `main`。
- 透過 pull request 提出修改，並由母專案合併。
- `developGitBranch` 雖然以 develop 開頭，但它是為了單一主題開的短期分支，不是 Git flow 裡長期存在的 `develop`。這裡也沒有 `release` 或 `hotfix` 分支。

跨帳號時先 fork 再發 PR 的做法，也稱為 **Forking workflow**。它回答的是「沒有寫入權限的人怎麼貢獻」，可以和 GitHub flow 一起使用，開源專案大多這樣做。

### 和標準 GitHub flow 不同的地方

這個例子為了示範而簡化，實際開發時建議這樣調整：

| 這個例子的做法 | 建議做法 | 原因 |
|---|---|---|
| `developGitBranch` 在本機直接合併到 `main` | 也發 PR 再合併 | 可以先審查，並留下討論紀錄 |
| 在 fork 的 `main` 上直接修改 | 開新分支再發 PR | `main` 保持乾淨才容易同步，也能同時進行多個 PR |
| 合併後保留分支 | 合併後刪除分支 | 避免分支越積越多 |

依照建議做法，在 fork 裡應該這樣做：

```bash
git switch main
git pull upstream main                # 先更新到最新
git switch -c add-notes               # 每個修改開一個分支

# 修改檔案
git add notes.md
git commit -m "add notes.md"
git push -u origin add-notes          # 接著到 GitHub 發 PR

# PR 合併後
git switch main
git pull upstream main
git branch -d add-notes
git push origin --delete add-notes
```

## 指令速查

| 動作 | 在哪裡做 | 指令或按鈕 |
|---|---|---|
| 分支 | 本機 | `git switch -c <分支>`、`git push -u origin <分支>` |
| 合併 | 本機 | `git switch main`、`git merge <分支>`、`git push origin main` |
| fork | GitHub | **Fork** → **Create fork** |
| pull request | GitHub | **Contribute** → **Open pull request** → **Merge pull request** |
| 查看歷史圖 | 本機 | `git log --oneline --graph --all` |

## 參考資料

- [阮一峰：Git 工作流程](https://www.ruanyifeng.com/blog/2015/12/git-workflow.html)
- [ByteByteGo：How does Git work?](https://bytebytego.com/guides/how-does-git-work/)
