# twbiz

台灣商務表單小工具：**統一編號驗證**、**民國日期轉換**、**國字大寫金額**。純 Python，沒有相依套件。

*Taiwan business-form helpers: tax ID validation, ROC (Minguo) dates and financial Chinese numerals. No dependencies.*

```
pip install twbiz
```

```python
from datetime import date
import twbiz

twbiz.is_valid_tax_id("22099131")                       # True

twbiz.format_roc_date(date(2026, 12, 26))               # '115/12/26'
twbiz.format_roc_date(date(2026, 12, 26), "compact")    # '1151226'
twbiz.format_roc_date(date(2026, 12, 26), "long")       # '民國115年12月26日'
twbiz.parse_roc_date("民國113年2月29日")                 # datetime.date(2024, 2, 29)

twbiz.to_financial_numeral(100050)                      # '壹拾萬零伍拾'
twbiz.format_amount(12345)                              # '新臺幣壹萬貳仟參佰肆拾伍元整'
```

## 函式

| 函式 | 說明 |
| --- | --- |
| `is_valid_tax_id(text)` | 檢查 8 碼統一編號的檢查碼 |
| `format_roc_date(date, style="slash")` | 西元轉民國，`style` 可用 `slash`、`compact`、`long` |
| `parse_roc_date(text)` | 民國字串轉 `datetime.date` |
| `to_financial_numeral(amount)` | 整數轉國字大寫 |
| `format_amount(amount)` | 同上，加上「新臺幣……元整」 |

## 規則與限制

- 統一編號採財政部財政資訊中心[現行規則](https://www.fia.gov.tw/singlehtml/3?cntId=c4d9cff38c8642ef8872774ee9987283)（可被 5 整除），新舊編號都適用。只檢查檢查碼，不會查詢該編號是否真的存在。
- `parse_roc_date` 接受 `115/12/26`、`115-12-26`、`115.12.26`、`1151226`、`115年12月26日`，前面可加「民國」或「中華民國」。沒有分隔符號時必須補滿 7 碼，例如 `0990105`。
- 日期範圍是民國 1 年到 999 年，不支援「民國前」。
- 金額範圍是 0 到 9,999,999,999,999,999 的整數，不支援角、分。
- 輸入不合法時丟出 `ValueError`；金額不是整數時丟出 `TypeError`。

## 授權

MIT
