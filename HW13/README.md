# 我看懂了 Lean 證明什麼，以及為何那樣就算證明完畢

Lean 檢查的事情只有一件：**「這個項 `t` 的型別，是不是命題 `P`？」**（寫作 `t : P`）

- 命題 `P` 是一個型別，證明 `t` 是這個型別的一個值。
- 建構值的每條規則，剛好就是一條邏輯推論規則。
- 所以型別檢查通過，代表從公理到 `P` 的每一步推論都合法，沒有跳步。這就是「證明完畢」。

但這句話有兩個前提要人自己看：**用了哪些公理**，以及**敘述 `P` 是不是你真正想證的事**。

下文的程式與輸出都實際跑過，環境是 Lean 4.36.0 與 [minilib](https://github.com/ccc-lean/lean-minilib/) commit `b0b2b73`。

---

## 1. Lean 證明了什麼：命題就是型別

| 數學 | Lean 裡的型別 | 怎樣算給出證明 |
|---|---|---|
| `P → Q` | 函數型別 | 寫一個函數，收到 `P` 的證明，交出 `Q` 的證明 |
| `P ∧ Q` | 序對 | 兩個證明都交：`⟨hp, hq⟩` |
| `P ∨ Q` | 二選一 | 交其中一個，並說明是哪邊：`Or.inl hp` 或 `Or.inr hq` |
| `∀ x, P x` | 依值函數 | 寫一個函數，對任意 `x` 交出 `P x` 的證明 |
| `∃ x, P x` | 依值序對 | 交一個 `w`，以及 `P w` 的證明 |
| `False` | 沒有建構子的型別 | 沒有辦法直接造出來 |
| `¬ P` | `P → False` | 假設 `P`，推出矛盾 |

最小的例子：

```lean
theorem and_swap (p q : Prop) : p ∧ q → q ∧ p :=
  fun h => ⟨h.2, h.1⟩
```

`h` 是 `p ∧ q` 的證明，拆成兩半後反過來組合，得到的東西型別正是 `q ∧ p`。這個函數就是證明本身，不是「用來說明證明的程式」。

用 tactic 寫也一樣：

```lean
theorem and_swap' (p q : Prop) : p ∧ q → q ∧ p := by
  intro h
  constructor
  · exact h.2
  · exact h.1
```

`#print` 兩者，印出的內容相同：

```text
fun p q h => ⟨h.right, h.left⟩
```

`by ...` 只是產生證明項的方法，最後留下來受檢查的是那個項。

## 2. 讀懂兩個真正的證明

### 2.1 反證法（`Minilib.Logic`）

```lean
axiom em (p : Prop) : p ∨ ¬ p

theorem by_contra {p : Prop} (h : ¬ p → False) : p := by
  cases em p with
  | inl hp => exact hp
  | inr hnp => exact absurd hnp h
```

由排中律，`p` 或 `¬p` 必有一個成立：

- 若是 `p`，已經得證。
- 若是 `¬p`，把它交給 `h` 得到矛盾，而矛盾可推出任何命題，包括 `p`。

`Or` 只有 `inl` 和 `inr` 兩個建構子，兩種情況都處理了，所以沒有遺漏。少寫一個分支，Lean 不會放行。

### 2.2 質數有無限多個（`Minilib.NumberTheory`）

```lean
theorem exists_prime_gt (n : Nat) : ∃ p, n < p ∧ Prime p := by
  have h2 : 2 ≤ fact n + 1 := by have := fact_pos n; omega
  obtain ⟨p, hp, hpd⟩ := exists_prime_dvd (fact n + 1) h2
  refine ⟨p, Nat.lt_of_not_le fun hpn => ?_, hp⟩
  have hdf : p ∣ fact n := dvd_fact (by have := hp.left; omega) hpn
  have h1 : p ∣ 1 := (Nat.dvd_add_right hdf).mp hpd
  have := hp.left
  rw [Nat.dvd_one.mp h1] at this
  omega
```

這就是 Euclid 的證明：

| Lean | 數學 |
|---|---|
| `h2` | `n! + 1 ≥ 2` |
| `obtain ⟨p, hp, hpd⟩` | 所以它有質因數 `p` |
| `refine ⟨p, …, hp⟩` | 主張這個 `p` 就是答案，剩下要證 `n < p` |
| `fun hpn => ?_` | 反設 `p ≤ n` |
| `hdf` | 那麼 `p ∣ n!` |
| `h1` | 又 `p ∣ n! + 1`，所以 `p ∣ 1` |
| `rw …; omega` | 於是 `p = 1`，與質數 `p ≥ 2` 矛盾 |

敘述裡沒有「無限」兩個字，它說的是「對每個 `n`，都有比 `n` 大的質數」。**這個轉譯是否等於「質數有無限多個」，要由人判斷，Lean 不會替我們判斷。**

## 3. 為何這樣就算證明完畢

### 3.1 每一步都有規則可查

傳統證明裡的「顯然」「同理可得」靠讀者相信。在 Lean 裡，每個子項都要有正確的型別，漏一步就對不上：

```lean
theorem wrong (p q : Prop) : p ∨ q → p :=
  fun h => h.1
```

```text
error: Invalid projection: ... has type `p ∨ q` which is not a one-constructor inductive type.
```

### 3.2 有限的證明可以涵蓋無限多個情況

Lean 沒有逐一測試 `n = 0, 1, 2, …`。它檢查的是一個**對任意 `n` 都適用的函數**，`n` 在裡面始終是變數，沒有用到任何特定數值的性質。

歸納法也不是額外的信念，而是 `Nat` 的消去規則：

```text
Nat.rec : motive 0 → ((n : Nat) → motive n → motive n.succ) → (t : Nat) → motive t
```

（為易讀起見略作簡寫。）自然數只能由 `zero` 和 `succ` 造出來，兩種造法都處理了，就處理了全部自然數。

這也是證明與測試的差別：測試一百萬個 `n`，仍然沒說到第一百萬零一個。

### 3.3 不能用循環論證混過去

```lean
theorem loop (p : Prop) : p := loop p
```

```text
error: fail to show termination for loop
```

如果允許這種寫法，任何命題都能「證明」。所以遞迴必須能證明會停止。

### 3.4 不必相信寫證明的人，只要相信 kernel

Tactic、自動化工具、人、AI 都可能出錯，但它們交出的證明項都要經過一個很小的 **kernel** 重新檢查。我寫了一個說謊的 tactic 來試：

```lean
import Lean
open Lean Elab Tactic

-- 不管目標是什麼，都交出 True.intro 並宣稱完成
elab "liar" : tactic => do
  (← getMainGoal).assign (mkConst ``True.intro)

theorem false_goal : 1 = 2 := by liar
```

```text
error: (kernel) declaration type mismatch, 'false_goal' has type
  True
but it is expected to have type
  1 = 2
```

Tactic 認為自己完成了，kernel 不接受。**找證明可以很難、很亂；檢查證明則是機械的。** 這也是可以放心讓 AI 寫 Lean 證明的理由：證明過程不必相信它，但它寫的敘述仍要人看。

## 4. 「編譯通過」還不等於「證明完畢」

以下四個例子，`lean` 都正常結束（exit code 0）：

| 寫法 | 實際情況 | 怎麼發現 |
|---|---|---|
| 證明裡寫 `sorry` | 根本沒證 | 有警告；`#print axioms` 出現 `sorryAx` |
| `axiom oops : 1 = 2`，再推出 `100 = 200` | 從錯誤的假設出發 | 沒有警告；`#print axioms` 出現 `oops` |
| 定義寫錯，例如 `def Perfect n := n < 0`，再證「完全數都是偶數」 | 證明完全正確，但沒有任何 `n` 滿足定義 | **工具都查不出來**，只能靠人讀定義 |
| 用 `debug.skipKernelTC` 關掉 kernel 檢查，塞進 `1 = 2` | 假定理，而且 `#print axioms` 說它「不依賴任何公理」 | 用 `leanchecker` 重新檢查會被拒絕 |

所以我認為的「證明完畢」是這四項都成立：

1. **編譯通過**，沒有錯誤，也沒有 `sorry` 警告。
2. **公理乾淨**：`#print axioms` 只列出我願意接受的公理。
3. **敘述正確**：我讀過定理敘述和它用到的每個定義，確定就是我想證的事。
4. 來源不可信或很重要時，**用獨立檢查器再驗一次**。

第 1、2、4 項交給機器，第 3 項只能由人負責。

## 5. 公理：證明的起點

證明不能無中生有，Lean 能做的是把起點全部列出來。Lean 有三條標準公理：

- `propext`：互相等價的命題相等。
- `Quot.sound`：有關係的元素在商型別中相等。
- `Classical.choice`：選擇公理；排中律 `Classical.em` 由這三條公理推出。

minilib 另外加了四條：排中律 `em`、實數型別 `Real`、實數是有序域、實數的完備性。

實際查詢的結果：

| 定理 | 依賴的公理 |
|---|---|
| `and_comm`、`demorgan_or`、`russell`（Russell 悖論） | 無 |
| `peano_induction` | 無 |
| `by_contra`、`demorgan_and`、`Fn.cantor` | `em` |
| `no_sqrt_two`（`p² = 2q²` 在 `q ≠ 0` 時無自然數解） | `propext`、`Quot.sound` |
| `exists_prime_gt`（質數無限） | `propext`、`em`、`Quot.sound` |
| `sqrt_two_irrational`、`Complex.fta`（代數基本定理） | 上述七條全部 |

從這張表看到兩件事：

- **√2 的核心論證不需要實數。** `no_sqrt_two` 只談自然數，沒用到任何實數公理。要談「實數 √2」時，才需要完備性來保證它存在。
- **minilib 的實數定理是相對的。** 它把實數當公理，沒有構造出來，所以準確的說法是「只要這些實數公理成立，定理就成立」。Mathlib 則是用有理數的 Cauchy 列把實數構造出來。

另外，`em` 在邏輯上是多餘的：`Classical.em` 已經能證明它。minilib 把它單獨列成公理，好處是一眼就能看出哪些定理用了古典邏輯。

## 6. 我對 minilib 做的檢查

| 檢查 | 結果 |
|---|---|
| `lake build Minilib` | 成功；有一些程式風格警告，沒有錯誤 |
| 搜尋原始碼中的 `sorry`、`native_decide` | 沒有 |
| `scripts/AxiomAudit.lean` | 3,654 條定理與 1,547 個定義／實例／結構，都沒有用到名單外的公理 |
| `leanchecker` 重播全部 240 個模組 | 通過 |
| 另一套獨立實作的檢查器 `nanoda`，檢查 5 條代表性定理及其全部依賴 | 4,104 個宣告，沒有錯誤 |
| 對照組：把假定理 `1 = 2` 交給 `leanchecker` 和 `nanoda` | 兩者都拒絕 |

5 條代表性定理是 `cantor`、`exists_prime_gt`、`no_sqrt_two`、`sqrt_two_irrational`、`fta`。

這些檢查**不包含**逐條確認 5,000 多個宣告的敘述是否符合數學原意。我只細讀了本文引用的部分。

## 7. Lean 沒有保證的事

- **敘述符合原意。** 例如自然數的 `1 - 2 = 0` 和 `1 / 0 = 0` 在 Lean 都成立，因為定義如此。看到 `-` 和 `/` 要先問是哪個型別上的運算。
- **公理本身一致。** 依 Gödel 第二不完備定理，夠強的一致系統無法證明自己一致。這是所有數學基礎共有的限制，不是 Lean 特有的。
- **kernel 和硬體沒有 bug。** 只能靠 kernel 夠小、用多個獨立實作交叉檢查來降低風險。

所以 Lean 沒有給出「絕對真理」。它把需要相信的東西，從「整篇證明的每一步」縮小成「公理、kernel、敘述」三項。

## 8. 自己重現

**安裝**：[官方建議](https://lean-lang.org/install/)先裝 VS Code，再裝 Lean 4 擴充套件，照它的設定指南完成。Linux／macOS 也可以[手動安裝](https://lean-lang.org/install/manual/)：

```bash
curl https://elan.lean-lang.org/elan-init.sh -sSf | sh
source $HOME/.elan/env
```

**建置並稽核 minilib**（雙核心機器約 4 分鐘，不需下載 Mathlib）：

```bash
git clone https://github.com/ccc-lean/lean-minilib.git
cd lean-minilib
lake build Minilib
lake env lean scripts/AxiomAudit.lean
lake env leanchecker Minilib.Logic Minilib.NumberTheory
```

`leanchecker` 沒有輸出就代表通過。

**查單一定理**：新增 `Test.lean`，再執行 `lake env lean Test.lean`。

```lean
import Minilib

#print Minilib.dne
#print axioms Minilib.NumberTheory.exists_prime_gt
```

## 9. 參考資料

1. [lean-minilib](https://github.com/ccc-lean/lean-minilib/)：本文引用的程式來源（MIT 授權）。公理說明見 `doc/axioms.md`。
2. [minilib 書：Logic](https://ccc-lean.github.io/lean-minilib-books/html/minilib/Logic.html)：逐行註解 `Logic.lean`，版本較舊。原網址 `/book/html/Logic.html` 已失效，這是目前的位置。
3. [用 Lean 學 AI 數學證明](https://cccbook.github.io/cccbook2026/%E9%9B%BB%E8%85%A6/%E6%95%B8%E5%AD%B8/%E7%94%A8Lean%E5%AD%B8AI%E6%95%B8%E5%AD%B8%E8%AD%89%E6%98%8E/)：2.2 節談可信核心，3.3 節談命題即型別。網站註明由 AI 生成、未經驗證。
4. [用 Lean 學數學](https://cccbook.github.io/cccbook2026/%E9%9B%BB%E8%85%A6/%E6%95%B8%E5%AD%B8/%E7%94%A8Lean%E5%AD%B8%E6%95%B8%E5%AD%B8/)：1.4 節是第一個證明。同樣註明由 AI 生成、未經驗證。
5. [Lean 官方手冊：Validating a Lean Proof](https://lean-lang.org/doc/reference/latest/ValidatingProofs/)：各種檢查方式能防什麼、不能防什麼。
