"""台灣商務表單小工具：統一編號驗證、民國日期轉換、國字大寫金額。"""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

__all__ = [
    "MAX_AMOUNT",
    "RocStyle",
    "format_amount",
    "format_roc_date",
    "is_valid_tax_id",
    "parse_roc_date",
    "to_financial_numeral",
]
__version__ = "0.1.0"

RocStyle = Literal["slash", "compact", "long"]

MAX_AMOUNT = 9_999_999_999_999_999
"""可轉換的最大金額（玖仟玖佰玖拾玖兆……）。"""

_TAX_ID = re.compile(r"[0-9]{8}")
_TAX_ID_WEIGHTS = (1, 2, 1, 2, 1, 2, 4, 1)

_BLANKS = " \t\r\n\u3000"
_ROC_LONG = re.compile(r"([0-9]{1,3})年([0-9]{1,2})月([0-9]{1,2})日")
_ROC_SEPARATED = re.compile(r"([0-9]{1,3})([/.\-])([0-9]{1,2})\2([0-9]{1,2})")
_ROC_COMPACT = re.compile(r"([0-9]{3})([0-9]{2})([0-9]{2})")

_DIGITS = "零壹貳參肆伍陸柒捌玖"
_PLACES = ((1000, "仟"), (100, "佰"), (10, "拾"), (1, ""))
_GROUPS = ((10**12, "兆"), (10**8, "億"), (10**4, "萬"), (1, ""))


def is_valid_tax_id(text: str) -> bool:
    """檢查營利事業統一編號（8 碼）的檢查碼是否正確。

    採財政部現行規則（可被 5 整除），新舊編號都適用。只檢查格式與檢查碼，
    不代表該編號真的有核發。``00000000`` 視為無效。

    >>> is_valid_tax_id("22099131")
    True
    >>> is_valid_tax_id("22099132")
    False
    """
    if not _TAX_ID.fullmatch(text) or text == "00000000":
        return False
    products = (int(digit) * weight for digit, weight in zip(text, _TAX_ID_WEIGHTS))
    total = sum(product // 10 + product % 10 for product in products)
    # 第 7 碼為 7 時，7×4=28、2+8=10，該位可取 1 或 0，兩種總和有一種整除即可。
    return total % 5 == 0 or (text[6] == "7" and (total + 1) % 5 == 0)


def format_roc_date(value: date, style: RocStyle = "slash") -> str:
    """把西元日期轉成民國日期字串。

    ``slash`` 是 ``115/12/26``，``compact`` 是補滿 7 碼的 ``1151226``，
    ``long`` 是 ``民國115年12月26日``。民國元年（1912）以前會丟出 ``ValueError``。

    >>> format_roc_date(date(2026, 12, 26), "long")
    '民國115年12月26日'
    """
    year = value.year - 1911
    if not 1 <= year <= 999:
        raise ValueError(f"日期超出民國 1 到 999 年：{value}")
    if style == "slash":
        return f"{year}/{value.month:02}/{value.day:02}"
    if style == "compact":
        return f"{year:03}{value.month:02}{value.day:02}"
    if style == "long":
        return f"民國{year}年{value.month}月{value.day}日"
    raise ValueError(f"未知的格式：{style!r}")


def parse_roc_date(text: str) -> date:
    """把民國日期字串轉成 ``datetime.date``。

    接受 ``115/12/26``、``115-12-26``、``115.12.26``、``1151226`` 與
    ``115年12月26日``，前面可加「民國」或「中華民國」。
    格式不符或日期不存在會丟出 ``ValueError``。

    >>> parse_roc_date("民國113年2月29日")
    datetime.date(2024, 2, 29)
    """
    body = text.strip(_BLANKS)
    for prefix in ("中華民國", "民國"):
        if body.startswith(prefix):
            body = body[len(prefix) :].strip(_BLANKS)
            break

    if match := _ROC_LONG.fullmatch(body.replace(" ", "").replace("\u3000", "")):
        year, month, day = match.groups()
    elif match := _ROC_SEPARATED.fullmatch(body):
        year, _, month, day = match.groups()
    elif match := _ROC_COMPACT.fullmatch(body):
        year, month, day = match.groups()
    else:
        raise ValueError(f"無法辨識的民國日期：{text!r}")

    if int(year) == 0:
        raise ValueError(f"民國沒有 0 年：{text!r}")
    try:
        return date(int(year) + 1911, int(month), int(day))
    except ValueError:
        raise ValueError(f"日期不存在：{text!r}") from None


def to_financial_numeral(amount: int) -> str:
    """把 0 到 ``MAX_AMOUNT`` 的整數轉成國字大寫。

    >>> to_financial_numeral(100050)
    '壹拾萬零伍拾'
    """
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise TypeError(f"金額必須是整數，收到 {type(amount).__name__}")
    if not 0 <= amount <= MAX_AMOUNT:
        raise ValueError(f"金額必須介於 0 與 {MAX_AMOUNT} 之間：{amount}")
    if amount == 0:
        return _DIGITS[0]

    result = ""
    skipped = False
    for size, unit in _GROUPS:
        group = amount // size % 10_000
        if group == 0:
            skipped = True
            continue
        # 中間有整組為零，或這一組不足四位時，前面要補「零」。
        if result and (skipped or group < 1000):
            result += _DIGITS[0]
        result += _group_numeral(group) + unit
        skipped = False
    return result


def format_amount(amount: int) -> str:
    """把整數金額轉成可直接填入表單的寫法。

    >>> format_amount(12345)
    '新臺幣壹萬貳仟參佰肆拾伍元整'
    """
    return f"新臺幣{to_financial_numeral(amount)}元整"


def _group_numeral(group: int) -> str:
    result = ""
    skipped = False
    for size, unit in _PLACES:
        digit = group // size % 10
        if digit == 0:
            skipped = True
            continue
        if result and skipped:
            result += _DIGITS[0]
        result += _DIGITS[digit] + unit
        skipped = False
    return result
