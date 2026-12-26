"""選課規則。畫面上的「不能加選的原因」和實際加選用的是同一個 blocker()，不會不一致。"""

from . import schedule
from .clock import stamp
from .courses import current_semester, enrolling_semester, get_section, student_sections
from .db import execute, log, one, query, transaction
from .rules import RuleError

PASSING_SCORE = 60


class StudentState:
    """判斷能否選課所需的學生資料，一次載入後可檢查許多門課。"""

    def __init__(self, student_id, semester):
        self.semester = semester
        self.chosen = student_sections(student_id, semester["id"])
        self.chosen_ids = {section["id"] for section in self.chosen}
        self.credits = sum(section["credits"] for section in self.chosen)
        self.passed = {
            row["course_id"]
            for row in query(
                "SELECT s.course_id FROM enrollments e JOIN sections s ON s.id = e.section_id"
                " WHERE e.student_id = ? AND s.grades_submitted_at IS NOT NULL AND e.score >= ?",
                student_id, PASSING_SCORE,
            )
        }  # fmt: skip
        current = current_semester()
        # 本學期正在修、成績還沒出來的先修課，先視為符合
        self.in_progress = (
            {s["course_id"] for s in student_sections(student_id, current["id"]) if not s["grades_submitted_at"]}
            if current and current["id"] != semester["id"]
            else set()
        )


def blocker(section, state):
    """回傳不能加選的原因；可以加選則回傳 None。"""
    if section["semester_id"] != state.semester["id"] or section["cancelled"]:
        return "這門課沒有開放選課"
    if section["id"] in state.chosen_ids:
        return "已選"
    if section["course_id"] in state.passed:
        return "已修過並及格"
    for chosen in state.chosen:
        if chosen["course_id"] == section["course_id"]:
            return "已選同一門課的其他班"
        if overlap := chosen["times"] & section["times"]:
            return f"與「{chosen['name']}」衝堂（{schedule.format_times(overlap)}）"
    needed = section["prerequisite_id"]
    if needed and needed not in state.passed and needed not in state.in_progress:
        return f"須先修過「{section['prerequisite']}」"
    if section["enrolled"] >= section["capacity"]:
        return "人數已滿"
    if state.credits + section["credits"] > state.semester["max_credits"]:
        return f"加選後會超過 {state.semester['max_credits']} 學分上限"
    return None


def _open_semester():
    semester = enrolling_semester()
    if semester is None:
        raise RuleError("目前不是選課期間。")
    return semester


def add_many(student_id, section_ids):
    """一次加選多門課。只要有一門不符規定就全部不加，課表不會變成半套。"""
    added = []
    with transaction():
        semester = _open_semester()
        for section_id in section_ids:
            section = get_section(section_id)
            if section is None:
                raise RuleError("找不到這門課。")
            if reason := blocker(section, StudentState(student_id, semester)):
                raise RuleError(f"無法加選「{section['name']}」：{reason}。")
            execute(
                "INSERT INTO enrollments (section_id, student_id, created_at) VALUES (?, ?, ?)",
                section_id, student_id, stamp(),
            )  # fmt: skip
            log("加選", f"{section['code']} {section['name']}")
            added.append(section)
    return added


def add(student_id, section_id):
    return add_many(student_id, [section_id])[0]


def drop(student_id, section_id):
    with transaction():
        semester = _open_semester()
        section = get_section(section_id)
        enrolled = one("SELECT id FROM enrollments WHERE section_id = ? AND student_id = ?", section_id, student_id)
        if section is None or enrolled is None:
            raise RuleError("你沒有選這門課。")
        if section["semester_id"] != semester["id"]:
            raise RuleError("這門課不在目前的選課學期，不能退選。")
        execute("DELETE FROM enrollments WHERE id = ?", enrolled["id"])
        log("退選", f"{section['code']} {section['name']}")
    return section
