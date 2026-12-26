//! 輸入檢查。錯誤訊息會直接顯示在網頁上，所以要寫清楚怎麼修正。

pub const MAX_AMOUNT: i64 = 10_000_000;
pub const MAX_MEMBERS: usize = 30;
pub const MAX_WEIGHT: i64 = 100;

/// 去掉前後空白並檢查長度。長度以字數計算，中文字算一個字。
pub fn text(value: &str, label: &str, limit: usize) -> Result<String, String> {
    let value = value.trim();
    if value.is_empty() {
        return Err(format!("請填寫{label}"));
    }
    if value.chars().count() > limit {
        return Err(format!("{label}最多 {limit} 個字"));
    }
    if value.chars().any(char::is_control) {
        return Err(format!("{label}不能包含換行或控制字元"));
    }
    Ok(value.to_string())
}

pub fn amount(value: i64) -> Result<i64, String> {
    if (1..=MAX_AMOUNT).contains(&value) {
        Ok(value)
    } else {
        Err("金額要在 1 到 10,000,000 之間".to_string())
    }
}

/// 檢查成員名單：2 到 30 人，名字不能重複。
pub fn members(names: &[String]) -> Result<Vec<String>, String> {
    let mut result: Vec<String> = Vec::new();
    for name in names {
        let name = text(name, "名字", 20)?;
        if result.contains(&name) {
            return Err(format!("名字「{name}」重複了，請加上區別"));
        }
        result.push(name);
    }
    if result.len() < 2 {
        return Err("至少要有 2 個人".to_string());
    }
    if result.len() > MAX_MEMBERS {
        return Err(format!("最多 {MAX_MEMBERS} 個人"));
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn names(list: &[&str]) -> Vec<String> {
        list.iter().map(|name| name.to_string()).collect()
    }

    #[test]
    fn text_is_trimmed_and_counted_by_characters() {
        assert_eq!(text("  海鮮  ", "項目", 2).unwrap(), "海鮮");
        assert_eq!(text("海鮮粥", "項目", 2).unwrap_err(), "項目最多 2 個字");
        assert_eq!(text(" \t ", "項目", 2).unwrap_err(), "請填寫項目");
        assert!(text("a\nb", "項目", 9).is_err());
    }

    #[test]
    fn amount_boundaries() {
        assert!(amount(0).is_err());
        assert!(amount(-5).is_err());
        assert_eq!(amount(1), Ok(1));
        assert_eq!(amount(MAX_AMOUNT), Ok(MAX_AMOUNT));
        assert!(amount(MAX_AMOUNT + 1).is_err());
    }

    #[test]
    fn member_list_rules() {
        assert_eq!(members(&names(&[" 小明 ", "小華"])).unwrap(), names(&["小明", "小華"]));
        assert!(members(&names(&["小明"])).unwrap_err().contains("至少"));
        assert!(members(&names(&["小明", " 小明"])).unwrap_err().contains("重複"));
        let many: Vec<String> = (0..=MAX_MEMBERS).map(|i| format!("人{i}")).collect();
        assert!(members(&many).is_err());
        assert!(members(&many[1..]).is_ok());
    }
}
