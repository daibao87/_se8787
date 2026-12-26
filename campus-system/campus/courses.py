"""學期與開課資料的查詢，以及管理員開課時的檢查。"""

from . import schedule
from .clock import stamp
from .db import execute, one, query, transaction
from .rules import RuleError

_SECTION_SQL = """
SELECT s.*, c.code, c.name, c.credits, c.category, c.department_id, c.prerequisite_id,
       p.name AS prerequisite, d.name AS department, t.name AS teacher,
       sem.year, sem.term,
       (SELECT COUNT(*) FROM enrollments e WHERE e.section_id = s.id) AS enrolled,
       (SELECT group_concat(weekday || '-' || period) FROM section_times st
         WHERE st.section_id = s.id) AS slots
FROM sections s
JOIN courses c ON c.id = s.course_id
JOIN departments d ON d.id = c.department_id
JOIN users t ON t.id = s.teacher_id
JOIN semesters sem ON sem.id = s.semester_id
LEFT JOIN courses p ON p.id = c.prerequisite_id
"""


def find_sections(where="1", *args):
    """where 只能傳程式裡寫死的條件；使用者輸入一律放在 args。"""
    rows = query(f"{_SECTION_SQL} WHERE {where} ORDER BY sem.year DESC, sem.term DESC, c.code, s.id", *args)
    return [{**dict(row), "times": schedule.unpack(row["slots"])} for row in rows]


def get_section(section_id):
    found = find_sections("s.id = ?", section_id)
    return found[0] if found else None


def student_sections(student_id, semester_id):
    return find_sections(
        "s.semester_id = ? AND s.cancelled = 0 AND s.id IN "
        "(SELECT section_id FROM enrollments WHERE student_id = ?)",
        semester_id, student_id,
    )  # fmt: skip


def teacher_sections(teacher_id, semester_id):
    return find_sections("s.semester_id = ? AND s.cancelled = 0 AND s.teacher_id = ?", semester_id, teacher_id)


# ---- 學期 ----


def semesters():
    return query("SELECT * FROM semesters ORDER BY year DESC, term DESC")


def current_semester():
    return one("SELECT * FROM semesters WHERE is_current = 1")


def enrolling_semester():
    """現在正開放選課的學期；沒有開放時回傳 None。"""
    moment = stamp()
    return one(
        "SELECT * FROM semesters WHERE enroll_open <= ? AND enroll_close > ? ORDER BY year DESC, term DESC",
        moment, moment,
    )  # fmt: skip


def upcoming_enrollment():
    return one("SELECT * FROM semesters WHERE enroll_open > ? ORDER BY enroll_open", stamp())


# ---- 開課 ----


def save_section(section_id, **values):
    with transaction():
        return write_section(section_id, **values)


def write_section(
    section_id, *, course_id, semester_id, teacher_id, room, capacity, times, syllabus, check_conflicts=True
):  # fmt: skip
    """新增（section_id 為 None）或修改開課，並檢查教師與教室是否衝突。必須在交易中呼叫。"""
    old = get_section(section_id) if section_id else None
    if old:
        if old["grades_submitted_at"]:
            raise RuleError("這門課的成績已送出，不能再修改開課資料。")
        if old["enrolled"] and (
            old["times"] != times or old["semester_id"] != semester_id or old["course_id"] != course_id
        ):
            raise RuleError("已有學生選課，不能更改課程、學期或上課時間。")
        if capacity < old["enrolled"]:
            raise RuleError(f"目前已有 {old['enrolled']} 人選課，人數上限不能低於這個數字。")

    others = "s.semester_id = ? AND s.cancelled = 0 AND s.id != ?"
    for other in find_sections(others, semester_id, section_id or 0) if check_conflicts else ():
        overlap = other["times"] & times
        if not overlap:
            continue
        when = schedule.format_times(overlap)
        if other["teacher_id"] == teacher_id:
            raise RuleError(f"{other['teacher']}老師在{when}已有「{other['name']}」。")
        if other["room"] == room:
            raise RuleError(f"{room} 在{when}已被「{other['name']}」使用。")

    values = (course_id, semester_id, teacher_id, room, capacity, syllabus)
    if old:
        execute(
            "UPDATE sections SET course_id=?, semester_id=?, teacher_id=?, room=?, capacity=?, syllabus=?"
            " WHERE id=?",
            *values, section_id,
        )  # fmt: skip
        execute("DELETE FROM section_times WHERE section_id = ?", section_id)
    else:
        section_id = execute(
            "INSERT INTO sections (course_id, semester_id, teacher_id, room, capacity, syllabus)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            *values,
        ).lastrowid
    for weekday, period in times:
        execute("INSERT INTO section_times VALUES (?, ?, ?)", section_id, weekday, period)
    return section_id
