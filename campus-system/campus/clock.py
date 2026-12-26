"""台灣時間。台灣沒有日光節約時間，用固定時差就不必依賴作業系統的時區資料。"""

from datetime import datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))


def now():
    return datetime.now(TAIPEI).replace(tzinfo=None)


def stamp(moment=None):
    """資料庫統一使用的時間格式，可以直接用字串比較先後。"""
    return (moment or now()).strftime("%Y-%m-%d %H:%M")
