# twbiz

台灣商務表單小工具：**統一編號驗證**、**民國日期轉換**、**國字大寫金額**。附 TypeScript 型別，沒有相依套件。

*Taiwan business-form helpers: tax ID validation, ROC (Minguo) dates and financial Chinese numerals. No dependencies.*

```
npm install @dai8787/twbiz
```

```js
import {
  formatAmount,
  formatRocDate,
  isValidTaxId,
  parseRocDate,
  toFinancialNumeral,
} from "@dai8787/twbiz";

isValidTaxId("22099131");                // true

formatRocDate("2026-12-26");             // "115/12/26"
formatRocDate("2026-12-26", "compact");  // "1151226"
formatRocDate("2026-12-26", "long");     // "民國115年12月26日"
parseRocDate("民國113年2月29日");         // "2024-02-29"

toFinancialNumeral(100050);              // "壹拾萬零伍拾"
formatAmount(12345);                     // "新臺幣壹萬貳仟參佰肆拾伍元整"
```

## 函式

| 函式 | 說明 |
| --- | --- |
| `isValidTaxId(text)` | 檢查 8 碼統一編號的檢查碼 |
| `formatRocDate(isoDate, style = "slash")` | 西元轉民國，`style` 可用 `slash`、`compact`、`long` |
| `parseRocDate(text)` | 民國字串轉 `YYYY-MM-DD` |
| `toFinancialNumeral(amount)` | 整數轉國字大寫 |
| `formatAmount(amount)` | 同上，加上「新臺幣……元整」 |

## 規則與限制

- 統一編號採財政部財政資訊中心[現行規則](https://www.fia.gov.tw/singlehtml/3?cntId=c4d9cff38c8642ef8872774ee9987283)（可被 5 整除），新舊編號都適用。只檢查檢查碼，不會查詢該編號是否真的存在。
- 日期一律用 `YYYY-MM-DD` 字串，不用 `Date`，避免時區造成差一天。
- `parseRocDate` 接受 `115/12/26`、`115-12-26`、`115.12.26`、`1151226`、`115年12月26日`，前面可加「民國」或「中華民國」。沒有分隔符號時必須補滿 7 碼，例如 `0990105`。
- 日期範圍是民國 1 年到 999 年，不支援「民國前」。
- 金額範圍是 0 到 9,999,999,999,999,999 的整數，不支援角、分。超過 `Number.MAX_SAFE_INTEGER` 請傳 `bigint`。
- 輸入不合法時丟出 `RangeError`；金額不是 `number` 或 `bigint` 時丟出 `TypeError`。
- 只提供 ES Module，需要 Node.js 20 以上。

## 授權

MIT
