# twbiz

台灣商務表單小工具：**統一編號驗證**、**民國日期轉換**、**國字大寫金額**。沒有相依套件。

*Taiwan business-form helpers: tax ID validation, ROC (Minguo) dates and financial Chinese numerals. No dependencies.*

```sh
cargo add twbiz
```

```rust
use twbiz::{
    format_amount, format_roc_date, is_valid_tax_id, parse_roc_date, to_financial_numeral, Date,
    RocStyle,
};

fn main() -> Result<(), twbiz::Error> {
    assert!(is_valid_tax_id("22099131"));

    let date = Date::new(2026, 12, 26)?;
    assert_eq!(format_roc_date(date, RocStyle::Slash)?, "115/12/26");
    assert_eq!(format_roc_date(date, RocStyle::Compact)?, "1151226");
    assert_eq!(format_roc_date(date, RocStyle::Long)?, "民國115年12月26日");
    assert_eq!(parse_roc_date("民國113年2月29日")?.to_string(), "2024-02-29");

    assert_eq!(to_financial_numeral(100_050)?, "壹拾萬零伍拾");
    assert_eq!(format_amount(12_345)?, "新臺幣壹萬貳仟參佰肆拾伍元整");
    Ok(())
}
```

## 函式

| 函式 | 說明 |
| --- | --- |
| `is_valid_tax_id(text)` | 檢查 8 碼統一編號的檢查碼 |
| `format_roc_date(date, style)` | 西元轉民國，`style` 可用 `Slash`、`Compact`、`Long` |
| `parse_roc_date(text)` | 民國字串轉 `Date` |
| `to_financial_numeral(amount)` | 整數轉國字大寫 |
| `format_amount(amount)` | 同上，加上「新臺幣……元整」 |

## 規則與限制

- 統一編號採財政部財政資訊中心[現行規則](https://www.fia.gov.tw/singlehtml/3?cntId=c4d9cff38c8642ef8872774ee9987283)（可被 5 整除），新舊編號都適用。只檢查檢查碼，不會查詢該編號是否真的存在。
- `parse_roc_date` 接受 `115/12/26`、`115-12-26`、`115.12.26`、`1151226`、`115年12月26日`，前面可加「民國」或「中華民國」。沒有分隔符號時必須補滿 7 碼，例如 `0990105`。
- 日期範圍是民國 1 年到 999 年，不支援「民國前」。
- 金額範圍是 0 到 9,999,999,999,999,999 的整數，不支援角、分。
- 輸入不合法時回傳 `twbiz::Error`，不會 panic。

## 授權

MIT
