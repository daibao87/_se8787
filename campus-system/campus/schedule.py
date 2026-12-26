"""上課時間：解析「一234,三5」、產生課表格子、檢查衝堂。"""

import re

from .rules import RuleError

WEEKDAYS = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "日"}
_DAY_NUMBER = {name: number for number, name in WEEKDAYS.items()}
_CODES = "123456789ABC"  # A、B、C 是晚上的第 10 到 12 節

PERIODS = {
    1: ("08:10", "09:00"), 2: ("09:10", "10:00"), 3: ("10:10", "11:00"), 4: ("11:10", "12:00"),
    5: ("13:10", "14:00"), 6: ("14:10", "15:00"), 7: ("15:10", "16:00"), 8: ("16:10", "17:00"),
    9: ("17:10", "18:00"), 10: ("18:20", "19:10"), 11: ("19:15", "20:05"), 12: ("20:10", "21:00"),
}  # fmt: skip


def period_code(period):
    return _CODES[period - 1]


def parse_times(text):
    """「一234,三5」轉成 {(1, 2), (1, 3), (1, 4), (3, 5)}。"""
    text = re.sub(r"[\s,，、]+", "", text).upper()
    if not re.fullmatch(rf"(?:[一二三四五六日][{_CODES}]+)+", text):
        raise RuleError("上課時間格式不正確，請寫成像「一234,三5」這樣。")
    return {
        (_DAY_NUMBER[day], _CODES.index(code) + 1)
        for day, codes in re.findall(rf"([一二三四五六日])([{_CODES}]+)", text)
        for code in codes
    }


def format_times(times):
    days = {}
    for weekday, period in sorted(times):
        days.setdefault(weekday, []).append(period_code(period))
    return " ".join(WEEKDAYS[day] + "".join(codes) for day, codes in days.items())


def unpack(text):
    """把 SQL group_concat 的「1-2,1-3」還原成集合。"""
    return {tuple(map(int, item.split("-"))) for item in (text or "").split(",") if item}


def build_grid(sections):
    """把開課清單排成課表。連續節次會合併成一格（rowspan）。"""
    slots = {slot: section for section in sections for slot in section["times"]}
    last_day = max([5] + [day for day, _ in slots])
    last_period = max([8] + [period for _, period in slots])
    colors = {section["id"]: index % 8 for index, section in enumerate(sections)}

    rows = []
    for period in range(1, last_period + 1):
        cells = []
        for day in range(1, last_day + 1):
            section = slots.get((day, period))
            if section is None:
                cells.append({"day": day, "section": None})
                continue
            above = slots.get((day, period - 1))
            if above is not None and above["id"] == section["id"] and period != 5:
                continue  # 已併入上一格；午休前後（第 4、5 節）不合併
            span = 1
            while (
                period + span != 5
                and (below := slots.get((day, period + span))) is not None
                and below["id"] == section["id"]
            ):
                span += 1
            cells.append({"day": day, "section": section, "span": span, "color": colors[section["id"]]})
        rows.append({"period": period, "code": period_code(period), "clock": PERIODS[period], "cells": cells})
    return {"days": range(1, last_day + 1), "rows": rows}


def today_classes(sections, weekday):
    """某一天的課，依時間排序：[(開始, 結束, section)]。"""
    result = []
    for section in sections:
        periods = sorted(period for day, period in section["times"] if day == weekday)
        if periods:
            result.append((PERIODS[periods[0]][0], PERIODS[periods[-1]][1], section))
    return sorted(result, key=lambda item: item[0])
