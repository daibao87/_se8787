"""成績登錄、歷年成績與畢業學分計算。"""

from .clock import stamp
from .courses import get_section
from .db import execute, log, one, query, transaction
from .enrollment import PASSING_SCORE
from .rules import RuleError


def grade_point(score):
    """百分制換算 4.0 制，採台灣大學常見的換算方式。"""
    for floor, point in ((80, 4), (70, 3), (60, 2), (50, 1)):
        if score >= floor:
            return point
    return 0


def _category(row, department_id):
    """外系課程對學生而言是選修。"""
    if row["category"] == "通識":
        return "通識"
    return row["category"] if row["department_id"] == department_id else "選修"


def _summary(rows):
    graded = [row for row in rows if row["score"] is not None and row["credits"]]
    total = sum(row["credits"] for row in graded)
    return {
        "taken": sum(row["credits"] for row in rows),
        "earned": sum(row["credits"] for row in rows if (row["score"] or 0) >= PASSING_SCORE),
        "average": round(sum(r["score"] * r["credits"] for r in graded) / total, 2) if total else None,
        "gpa": round(sum(grade_point(r["score"]) * r["credits"] for r in graded) / total, 2) if total else None,
    }


def transcript(student):
    """依學期分組的歷年成績。老師還沒送出的成績不會出現分數。"""
    rows = query(
        """SELECT c.id AS course_id, c.code, c.name, c.credits, c.category, c.department_id,
                  sem.id AS semester_id, sem.year, sem.term,
                  CASE WHEN s.grades_submitted_at IS NOT NULL THEN e.score END AS score
           FROM enrollments e
           JOIN sections s ON s.id = e.section_id
           JOIN courses c ON c.id = s.course_id
           JOIN semesters sem ON sem.id = s.semester_id
           WHERE e.student_id = ? AND s.cancelled = 0
             AND (sem.year, sem.term) <= (SELECT year, term FROM semesters WHERE is_current = 1)
           ORDER BY sem.year DESC, sem.term DESC, c.code""",
        student["id"],
    )
    rows = [{**dict(row), "category": _category(row, student["department_id"])} for row in rows]
    groups = {}
    for row in rows:
        groups.setdefault(row["semester_id"], []).append(row)
    terms = [
        {"year": items[0]["year"], "term": items[0]["term"], "rows": items, **_summary(items)}
        for items in groups.values()
    ]
    return {"terms": terms, **_summary([row for row in rows if row["score"] is not None])}


def graduation_progress(student):
    """各類別已取得的學分。同一門課及格多次只算一次。"""
    needs = one("SELECT * FROM departments WHERE id = ?", student["department_id"])
    passed, pending = {}, {}
    for term in transcript(student)["terms"]:
        for row in term["rows"]:
            if row["score"] is None:
                pending[row["course_id"]] = row
            elif row["score"] >= PASSING_SCORE:
                passed[row["course_id"]] = row
    pending = {key: row for key, row in pending.items() if key not in passed}

    result = []
    for name, need in (
        ("必修", needs["need_required"]), ("選修", needs["need_elective"]), ("通識", needs["need_general"]),
    ):  # fmt: skip
        done = [row for row in passed.values() if row["category"] == name]
        doing = [row for row in pending.values() if row["category"] == name]
        earned = sum(row["credits"] for row in done)
        result.append(
            {
                "name": name,
                "need": need,
                "earned": earned,
                "pending": sum(row["credits"] for row in doing),
                "missing": max(0, need - earned),
                "courses": sorted(done, key=lambda row: row["code"]),
                "doing": sorted(doing, key=lambda row: row["code"]),
            }
        )
    missing_courses = query(
        "SELECT code, name, credits, id FROM courses WHERE department_id = ? AND category = '必修' ORDER BY code",
        student["department_id"],
    )
    return {
        "groups": result,
        "need": sum(group["need"] for group in result),
        "earned": sum(group["earned"] for group in result),
        # 某一類超修的學分不能補另一類，所以缺額要逐類加總
        "missing": sum(group["missing"] for group in result),
        "missing_courses": [c for c in missing_courses if c["id"] not in passed and c["id"] not in pending],
    }


# ---- 教師登錄 ----


def roster(section_id):
    return query(
        """SELECT e.id, e.score, u.account, u.name, u.admission_year, d.name AS department
           FROM enrollments e JOIN users u ON u.id = e.student_id
           LEFT JOIN departments d ON d.id = u.department_id
           WHERE e.section_id = ? ORDER BY u.account""",
        section_id,
    )


def _parse_score(text, name):
    text = text.strip()
    if not text:
        return None
    if not (text.isascii() and text.isdigit() and int(text) <= 100):
        raise RuleError(f"{name}的成績「{text}」無效，請填 0 到 100 的整數。")
    return int(text)


def save_scores(section_id, scores, submit=False):
    """scores 是 {選課編號: 輸入文字}。有任何一筆錯誤就整批不存。"""
    with transaction():
        section = get_section(section_id)
        if section["grades_submitted_at"]:
            raise RuleError("成績已送出，如需更正請洽教務處退回。")
        if section["cancelled"]:
            raise RuleError("這門課已停開。")
        missing = []
        for row in roster(section_id):
            score = _parse_score(scores.get(row["id"], ""), row["name"])
            if score is None:
                missing.append(row["name"])
            execute("UPDATE enrollments SET score = ? WHERE id = ?", score, row["id"])
        if submit:
            if missing:
                raise RuleError(f"還有 {len(missing)} 位學生沒有成績：{'、'.join(missing[:5])}。")
            execute("UPDATE sections SET grades_submitted_at = ? WHERE id = ?", stamp(), section_id)
            log("送出成績", f"{section['code']} {section['name']}")


def reopen(section_id):
    """教務處退回成績，讓老師更正。"""
    with transaction():
        section = get_section(section_id)
        execute("UPDATE sections SET grades_submitted_at = NULL WHERE id = ?", section_id)
        log("退回成績", f"{section['code']} {section['name']}")
