use twbiz::{
    format_amount, format_roc_date, is_valid_tax_id, parse_roc_date, to_financial_numeral, Date,
    Error, RocStyle, MAX_AMOUNT,
};

fn iso_date(text: &str) -> Result<Date, Error> {
    let mut parts = text.split('-').map(|part| part.parse::<u32>().unwrap());
    let (year, month, day) = (
        parts.next().unwrap(),
        parts.next().unwrap(),
        parts.next().unwrap(),
    );
    Date::new(year as i32, month, day)
}

fn run(function: &str, value: &str, option: &str) -> String {
    let result = match function {
        "tax_id" => Ok(is_valid_tax_id(value).to_string()),
        "format_date" => {
            let style = match option {
                "slash" => RocStyle::Slash,
                "compact" => RocStyle::Compact,
                "long" => RocStyle::Long,
                other => panic!("unknown style {other}"),
            };
            iso_date(value).and_then(|date| format_roc_date(date, style))
        }
        "parse_date" => parse_roc_date(value).map(|date| date.to_string()),
        "numeral" => to_financial_numeral(value.parse().unwrap()),
        other => panic!("unknown function {other}"),
    };
    result.unwrap_or_else(|_| "error".to_owned())
}

#[test]
fn shared_vectors() {
    let rows: Vec<&str> = include_str!("vectors.tsv").lines().collect();
    assert!(rows.len() > 50);
    for row in rows {
        let columns: Vec<&str> = row.split('\t').collect();
        assert_eq!(run(columns[0], columns[1], columns[2]), columns[3], "{row}");
    }
}

#[test]
fn amounts() {
    assert_eq!(format_amount(0).unwrap(), "新臺幣零元整");
    assert_eq!(format_amount(MAX_AMOUNT + 1), Err(Error::AmountOutOfRange));
    assert_eq!(format_amount(u64::MAX), Err(Error::AmountOutOfRange));
}

#[test]
fn error_kinds() {
    assert_eq!(parse_roc_date("yesterday"), Err(Error::UnrecognizedDate));
    assert_eq!(parse_roc_date("115/02/29"), Err(Error::InvalidDate));
    assert_eq!(parse_roc_date("0/01/01"), Err(Error::DateOutOfRange));
}
