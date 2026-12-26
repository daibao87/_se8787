"""教師功能：授課班級、名單、成績登錄、假單審核。"""

import csv
import io

from flask import Blueprint, Response, abort, g, redirect, render_template, request, url_for

from .. import courses, grades, leaves
from ..db import execute
from ..rules import RuleError
from ..security import role_required
from . import attempt

bp = Blueprint("teacher", __name__, url_prefix="/teacher")


def _own_section(section_id):
    """只能操作自己授課的班級。別人的班一律回 404，不透露是否存在。"""
    section = courses.get_section(section_id)
    if section is None or section["teacher_id"] != g.user["id"]:
        abort(404)
    return section


@bp.get("/sections")
@role_required("teacher")
def sections():
    rows = courses.find_sections("s.teacher_id = ? AND s.cancelled = 0", g.user["id"])
    terms = {}
    for row in rows:
        terms.setdefault((row["year"], row["term"]), []).append(row)
    return render_template("teacher/sections.html", terms=terms)


@bp.route("/sections/<int:section_id>", methods=["GET", "POST"])
@role_required("teacher")
def section(section_id):
    current = _own_section(section_id)
    entered = {}
    if request.method == "POST":
        entered = {int(k[6:]): v for k, v in request.form.items() if k.startswith("score-") and k[6:].isdigit()}
        submit = request.form.get("action") == "submit"
        message = "成績已送出，學生現在可以查詢。" if submit else "成績已暫存，學生還看不到。"
        if attempt(grades.save_scores, section_id, entered, submit=submit, success=message):
            return redirect(url_for("teacher.section", section_id=section_id))
    # 存檔失敗時保留老師剛才輸入的內容，不必重打
    roster = [{**dict(row), "shown": entered.get(row["id"], row["score"])} for row in grades.roster(section_id)]
    semester = courses.current_semester()
    started = (current["year"], current["term"]) <= (semester["year"], semester["term"])
    return render_template("teacher/section.html", section=current, roster=roster, started=started)


@bp.post("/sections/<int:section_id>/syllabus")
@role_required("teacher")
def syllabus(section_id):
    _own_section(section_id)

    def save():
        text = request.form.get("syllabus", "").strip()
        if len(text) > 5000:
            raise RuleError("課程大綱最多 5000 字。")
        execute("UPDATE sections SET syllabus = ? WHERE id = ?", text, section_id)

    attempt(save, success="課程大綱已更新。")
    return redirect(url_for("teacher.section", section_id=section_id))


def _safe_cell(value):
    """避免 Excel 把 = + - @ 開頭的文字當成公式執行。"""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@bp.get("/sections/<int:section_id>/roster.csv")
@role_required("teacher")
def roster_csv(section_id):
    section = _own_section(section_id)
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["學號", "姓名", "系所", "成績"])
    for row in grades.roster(section_id):
        writer.writerow([_safe_cell(row[key]) for key in ("account", "name", "department", "score")])
    return Response(
        "\ufeff" + buffer.getvalue(),  # BOM 讓 Excel 正確顯示中文
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=roster-{section['id']}.csv"},
    )


@bp.get("/leaves")
@role_required("teacher")
def leave_list():
    return render_template("teacher/leaves.html", leaves=leaves.of_advisor(g.user["id"]))


@bp.post("/leaves/<int:leave_id>")
@role_required("teacher")
def review(leave_id):
    approve = request.form.get("action") == "approve"
    message = "已核准假單。" if approve else "已退回假單。"
    attempt(leaves.review, g.user["id"], leave_id, approve, request.form.get("note", ""), success=message)
    return redirect(url_for("teacher.leave_list"))
