"""把課表轉成 iCalendar，可匯入 Google 日曆、Apple 行事曆與 Outlook。"""

from datetime import date, datetime, timedelta, timezone

from .schedule import PERIODS

_BYDAY = {1: "MO", 2: "TU", 3: "WE", 4: "TH", 5: "FR", 6: "SA", 7: "SU"}


def _escape(text):
    return text.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,").replace("\n", r"\n")


def _fold(line):
    """規格要求每行不超過 75 個位元組，而且不能切斷中文字。"""
    parts, current, size = [], "", 0
    for char in line:
        width = len(char.encode())
        if size + width > 74:
            parts.append(current)
            current, size = "", 0
        current += char
        size += width
    return "\r\n ".join([*parts, current])


def _utc(day, clock):
    """台灣時間減 8 小時。上課都在 08:00 之後，換算後仍是同一天。"""
    moment = datetime.combine(day, datetime.strptime(clock, "%H:%M").time()) - timedelta(hours=8)
    return moment.strftime("%Y%m%dT%H%M%SZ")


def _blocks(times):
    """把節次合併成連續區段：[(星期, 第一節, 最後一節)]。午休前後分開。"""
    blocks = []
    for weekday, period in sorted(times):
        if blocks and blocks[-1][0] == weekday and blocks[-1][2] == period - 1 and period != 5:
            blocks[-1][2] = period
        else:
            blocks.append([weekday, period, period])
    return blocks


def calendar(sections, semester):
    start, end = date.fromisoformat(semester["starts_on"]), date.fromisoformat(semester["ends_on"])
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//campus-system//timetable//ZH", "CALSCALE:GREGORIAN"]
    for section in sections:
        for weekday, first, last in _blocks(section["times"]):
            day = start + timedelta(days=(weekday - start.isoweekday()) % 7)
            lines += [
                "BEGIN:VEVENT",
                f"UID:section-{section['id']}-{weekday}-{first}@campus-system",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{_utc(day, PERIODS[first][0])}",
                f"DTEND:{_utc(day, PERIODS[last][1])}",
                f"RRULE:FREQ=WEEKLY;BYDAY={_BYDAY[weekday]};UNTIL={_utc(end, '23:59')}",
                f"SUMMARY:{_escape(section['name'])}",
                f"LOCATION:{_escape(section['room'])}",
                f"DESCRIPTION:{_escape(section['teacher'] + '老師')}",
                "END:VEVENT",
            ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"
