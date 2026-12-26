#![doc = include_str!("../README.md")]
#![forbid(unsafe_code)]
#![warn(missing_docs)]

use std::fmt;

/// 可轉換的最大金額（玖仟玖佰玖拾玖兆……）。
pub const MAX_AMOUNT: u64 = 9_999_999_999_999_999;

const TAX_ID_WEIGHTS: [u32; 8] = [1, 2, 1, 2, 1, 2, 4, 1];
const BLANKS: [char; 5] = [' ', '\t', '\r', '\n', '\u{3000}'];

const DIGITS: [&str; 10] = ["零", "壹", "貳", "參", "肆", "伍", "陸", "柒", "捌", "玖"];
const PLACES: [(u64, &str); 4] = [(1000, "仟"), (100, "佰"), (10, "拾"), (1, "")];
const GROUPS: [(u64, &str); 4] = [
    (1_000_000_000_000, "兆"),
    (100_000_000, "億"),
    (10_000, "萬"),
    (1, ""),
];

/// 轉換失敗的原因。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[non_exhaustive]
pub enum Error {
    /// 字串不是可辨識的民國日期格式。
    UnrecognizedDate,
    /// 日期不存在，例如 2 月 30 日。
    InvalidDate,
    /// 日期不在民國 1 到 999 年之間。
    DateOutOfRange,
    /// 金額大於 [`MAX_AMOUNT`]。
    AmountOutOfRange,
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Error::UnrecognizedDate => "無法辨識的民國日期",
            Error::InvalidDate => "日期不存在",
            Error::DateOutOfRange => "日期超出民國 1 到 999 年",
            Error::AmountOutOfRange => "金額超出可轉換的範圍",
        })
    }
}

impl std::error::Error for Error {}

/// 西元日期。`Display` 輸出 `YYYY-MM-DD`。
///
/// 欄位型別與 `chrono::Datelike` 相同，可以直接寫
/// `Date::new(d.year(), d.month(), d.day())`。
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Date {
    year: i32,
    month: u32,
    day: u32,
}

impl Date {
    /// 建立西元 1 到 9999 年之間的日期，日期不存在時回傳 [`Error::InvalidDate`]。
    pub fn new(year: i32, month: u32, day: u32) -> Result<Self, Error> {
        let leap = (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
        let days = match month {
            2 if leap => 29,
            2 => 28,
            4 | 6 | 9 | 11 => 30,
            1..=12 => 31,
            _ => 0,
        };
        if (1..=9999).contains(&year) && (1..=days).contains(&day) {
            Ok(Self { year, month, day })
        } else {
            Err(Error::InvalidDate)
        }
    }

    /// 西元年。
    pub fn year(&self) -> i32 {
        self.year
    }

    /// 月，1 到 12。
    pub fn month(&self) -> u32 {
        self.month
    }

    /// 日，1 到 31。
    pub fn day(&self) -> u32 {
        self.day
    }
}

impl fmt::Display for Date {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{:04}-{:02}-{:02}", self.year, self.month, self.day)
    }
}

/// 民國日期的輸出格式。
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum RocStyle {
    /// `115/12/26`
    #[default]
    Slash,
    /// 補滿 7 碼的 `1151226`
    Compact,
    /// `民國115年12月26日`
    Long,
}

/// 檢查營利事業統一編號（8 碼）的檢查碼是否正確。
///
/// 採財政部現行規則（可被 5 整除），新舊編號都適用。只檢查格式與檢查碼，
/// 不代表該編號真的有核發。`00000000` 視為無效。
///
/// ```
/// assert!(twbiz::is_valid_tax_id("22099131"));
/// assert!(!twbiz::is_valid_tax_id("22099132"));
/// ```
pub fn is_valid_tax_id(text: &str) -> bool {
    let bytes = text.as_bytes();
    if bytes.len() != 8 || !bytes.iter().all(u8::is_ascii_digit) || text == "00000000" {
        return false;
    }
    let total: u32 = bytes
        .iter()
        .zip(TAX_ID_WEIGHTS)
        .map(|(byte, weight)| {
            let product = u32::from(byte - b'0') * weight;
            product / 10 + product % 10
        })
        .sum();
    // 第 7 碼為 7 時，7×4=28、2+8=10，該位可取 1 或 0，兩種總和有一種整除即可。
    total.is_multiple_of(5) || (bytes[6] == b'7' && (total + 1).is_multiple_of(5))
}

/// 把西元日期轉成民國日期字串，早於民國元年（1912）會回傳錯誤。
///
/// ```
/// use twbiz::{format_roc_date, Date, RocStyle};
///
/// let date = Date::new(2026, 12, 26)?;
/// assert_eq!(format_roc_date(date, RocStyle::Long)?, "民國115年12月26日");
/// # Ok::<(), twbiz::Error>(())
/// ```
pub fn format_roc_date(date: Date, style: RocStyle) -> Result<String, Error> {
    let Date { year, month, day } = date;
    let year = year - 1911;
    if !(1..=999).contains(&year) {
        return Err(Error::DateOutOfRange);
    }
    Ok(match style {
        RocStyle::Slash => format!("{year}/{month:02}/{day:02}"),
        RocStyle::Compact => format!("{year:03}{month:02}{day:02}"),
        RocStyle::Long => format!("民國{year}年{month}月{day}日"),
    })
}

/// 把民國日期字串轉成 [`Date`]。
///
/// 接受 `115/12/26`、`115-12-26`、`115.12.26`、`1151226` 與 `115年12月26日`，
/// 前面可加「民國」或「中華民國」。
///
/// ```
/// let date = twbiz::parse_roc_date("民國113年2月29日")?;
/// assert_eq!(date.to_string(), "2024-02-29");
/// # Ok::<(), twbiz::Error>(())
/// ```
pub fn parse_roc_date(text: &str) -> Result<Date, Error> {
    let body = text.trim_matches(BLANKS);
    let body = body
        .strip_prefix("中華民國")
        .or_else(|| body.strip_prefix("民國"))
        .unwrap_or(body)
        .trim_matches(BLANKS);

    let (year, month, day) = split_long(body)
        .or_else(|| split_separated(body))
        .or_else(|| split_compact(body))
        .ok_or(Error::UnrecognizedDate)?;
    if year == 0 {
        return Err(Error::DateOutOfRange);
    }
    Date::new(year as i32 + 1911, month, day)
}

/// 把 0 到 [`MAX_AMOUNT`] 的整數轉成國字大寫。
///
/// ```
/// assert_eq!(twbiz::to_financial_numeral(100_050)?, "壹拾萬零伍拾");
/// # Ok::<(), twbiz::Error>(())
/// ```
pub fn to_financial_numeral(amount: u64) -> Result<String, Error> {
    if amount > MAX_AMOUNT {
        return Err(Error::AmountOutOfRange);
    }
    if amount == 0 {
        return Ok(DIGITS[0].to_owned());
    }

    let mut result = String::new();
    let mut skipped = false;
    for (size, unit) in GROUPS {
        let group = amount / size % 10_000;
        if group == 0 {
            skipped = true;
            continue;
        }
        // 中間有整組為零，或這一組不足四位時，前面要補「零」。
        if !result.is_empty() && (skipped || group < 1000) {
            result.push_str(DIGITS[0]);
        }
        push_group(&mut result, group);
        result.push_str(unit);
        skipped = false;
    }
    Ok(result)
}

/// 把整數金額轉成可直接填入表單的寫法。
///
/// ```
/// assert_eq!(twbiz::format_amount(12_345)?, "新臺幣壹萬貳仟參佰肆拾伍元整");
/// # Ok::<(), twbiz::Error>(())
/// ```
pub fn format_amount(amount: u64) -> Result<String, Error> {
    Ok(format!("新臺幣{}元整", to_financial_numeral(amount)?))
}

fn push_group(result: &mut String, group: u64) {
    let mut started = false;
    let mut skipped = false;
    for (size, unit) in PLACES {
        let digit = (group / size % 10) as usize;
        if digit == 0 {
            skipped = true;
            continue;
        }
        if started && skipped {
            result.push_str(DIGITS[0]);
        }
        result.push_str(DIGITS[digit]);
        result.push_str(unit);
        started = true;
        skipped = false;
    }
}

type Parts = (u32, u32, u32);

fn split_long(body: &str) -> Option<Parts> {
    let body = body.replace([' ', '\u{3000}'], "");
    let (year, rest) = body.split_once('年')?;
    let (month, rest) = rest.split_once('月')?;
    let day = rest.strip_suffix('日')?;
    Some((number(year, 3)?, number(month, 2)?, number(day, 2)?))
}

fn split_separated(body: &str) -> Option<Parts> {
    let separator = body.chars().find(|c| matches!(c, '/' | '.' | '-'))?;
    let (year, rest) = body.split_once(separator)?;
    let (month, day) = rest.split_once(separator)?;
    Some((number(year, 3)?, number(month, 2)?, number(day, 2)?))
}

fn split_compact(body: &str) -> Option<Parts> {
    if body.len() != 7 || !body.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    Some((
        number(&body[..3], 3)?,
        number(&body[3..5], 2)?,
        number(&body[5..], 2)?,
    ))
}

fn number(text: &str, max_digits: usize) -> Option<u32> {
    let valid = (1..=max_digits).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_digit());
    valid.then(|| text.parse().ok()).flatten()
}
