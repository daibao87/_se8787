"""請假申請與審核。"""

from datetime import date, timedelta

from .clock import now, stamp
from .courses import current_semester, student_sections
from .db import execute, log, one, query, transaction
from .rules import RuleError

KINDS = ("事假", "病假", "公假", "喪假", "生理假", "身心調適假")
MAX_DAYS = 30


def _date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise RuleError("請填寫正確的起訖日期。") from None


def affected_periods(student_id, start, end):
    """這段期間會缺席幾節課（依本學期課表計算）。"""
    semester = current_semester()
    if semester is None:
        return 0
    per_day = {}
    for section in student_sections(student_id, semester["id"]):
        for weekday, _ in section["times"]:
            per_day[weekday] = per_day.get(weekday, 0) + 1
    start, end = date.fromisoformat(start), date.fromisoformat(end)
    days = (start + timedelta(n) for n in range((end - start).days + 1))
    return sum(per_day.get(day.isoweekday(), 0) for day in days)


def apply(student, kind, start_text, end_text, reason):
    start, end, reason = _date(start_text), _date(end_text), reason.strip()
    if kind not in KINDS:
        raise RuleError("請選擇假別。")
    if end < start:
        raise RuleError("結束日期不能早於開始日期。")
    if (end - start).days >= MAX_DAYS:
        raise RuleError(f"一張假單最多 {MAX_DAYS} 天。")
    if abs((start - now().date()).days) > 180:
        raise RuleError("開始日期距離今天超過半年，請確認日期。")
    if not reason or len(reason) > 500:
        raise RuleError("請填寫事由（500 字以內）。")
    if student["advisor_id"] is None:
        raise RuleError("你還沒有導師，無法送出假單，請洽系辦公室。")
    with transaction():
        clash = one(
            "SELECT start_date, end_date FROM leaves WHERE student_id = ? AND status IN ('待審核', '已核准')"
            " AND start_date <= ? AND end_date >= ?",
            student["id"], end.isoformat(), start.isoformat(),
        )  # fmt: skip
        if clash:
            raise RuleError(f"與已申請的假單重疊（{clash['start_date']} 到 {clash['end_date']}）。")
        execute(
            "INSERT INTO leaves (student_id, kind, start_date, end_date, reason, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            student["id"], kind, start.isoformat(), end.isoformat(), reason, stamp(),
        )  # fmt: skip


def withdraw(student_id, leave_id):
    changed = execute(
        "UPDATE leaves SET status = '已撤回' WHERE id = ? AND student_id = ? AND status = '待審核'",
        leave_id, student_id,
    ).rowcount  # fmt: skip
    if not changed:
        raise RuleError("只有待審核的假單可以撤回。")


def _with_periods(rows):
    return [
        {**dict(row), "periods": affected_periods(row["student_id"], row["start_date"], row["end_date"])} for row in rows
    ]


def of_student(student_id):
    return _with_periods(
        query(
            "SELECT l.*, r.name AS reviewer FROM leaves l LEFT JOIN users r ON r.id = l.reviewer_id"
            " WHERE student_id = ? ORDER BY l.id DESC",
            student_id,
        )
    )


def of_advisor(teacher_id):
    return _with_periods(
        query(
            "SELECT l.*, u.name, u.account FROM leaves l JOIN users u ON u.id = l.student_id"
            " WHERE u.advisor_id = ? AND l.status != '已撤回' ORDER BY l.status = '待審核' DESC, l.id DESC",
            teacher_id,
        )
    )


def review(teacher_id, leave_id, approve, note):
    note = note.strip()[:200]
    if not approve and not note:
        raise RuleError("不核准時請填寫原因，讓學生知道如何處理。")
    changed = execute(
        "UPDATE leaves SET status = ?, reviewer_id = ?, review_note = ?, reviewed_at = ?"
        " WHERE id = ? AND status = '待審核' AND student_id IN (SELECT id FROM users WHERE advisor_id = ?)",
        "已核准" if approve else "未核准", teacher_id, note, stamp(), leave_id, teacher_id,
    ).rowcount  # fmt: skip
    if not changed:
        raise RuleError("這張假單已處理過，或不是由你審核。")
    log("審核假單", f"假單 {leave_id}：{'核准' if approve else '不核准'}")
