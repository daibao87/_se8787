"""所有身分共用的頁面：首頁、公告、個人資料。"""

import re

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from .. import courses, schedule
from ..clock import now
from ..db import execute, one, one_or_404, query
from ..security import role_required

bp = Blueprint("main", __name__)

_ANNOUNCEMENTS = (
    "SELECT a.*, u.name AS author FROM announcements a JOIN users u ON u.id = a.author_id"
    " ORDER BY a.pinned DESC, a.published_at DESC, a.id DESC"
)


@bp.get("/")
@role_required()
def home():
    semester = courses.current_semester()
    data = {"semester": semester, "announcements": query(_ANNOUNCEMENTS + " LIMIT 6")}
    role = g.user["role"]
    if role == "admin":
        data["counts"] = one(
            """SELECT (SELECT COUNT(*) FROM users WHERE role = 'student' AND active = 1) AS students,
                      (SELECT COUNT(*) FROM users WHERE role = 'teacher' AND active = 1) AS teachers,
                      (SELECT COUNT(*) FROM sections WHERE semester_id = ? AND cancelled = 0) AS sections,
                      (SELECT COUNT(*) FROM sections WHERE semester_id = ? AND cancelled = 0
                        AND grades_submitted_at IS NULL) AS ungraded""",
            semester["id"], semester["id"],
        )  # fmt: skip
        data["log"] = query(
            "SELECT l.*, u.name FROM audit_log l LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT 8"
        )
    else:
        find = courses.student_sections if role == "student" else courses.teacher_sections
        sections = find(g.user["id"], semester["id"])
        data["grid"] = schedule.build_grid(sections)
        data["today"] = schedule.today_classes(sections, now().isoweekday())
        data["weekday"] = now().isoweekday()
        data["clock"] = now().strftime("%H:%M")
        if role == "student":
            data["pending_leaves"] = one(
                "SELECT COUNT(*) AS n FROM leaves WHERE student_id = ? AND status = '待審核'", g.user["id"]
            )["n"]
        else:
            data["ungraded"] = [section for section in sections if not section["grades_submitted_at"]]
            data["pending_leaves"] = one(
                "SELECT COUNT(*) AS n FROM leaves l JOIN users u ON u.id = l.student_id"
                " WHERE u.advisor_id = ? AND l.status = '待審核'",
                g.user["id"],
            )["n"]
    data["enrolling"] = courses.enrolling_semester()
    data["upcoming"] = courses.upcoming_enrollment()
    return render_template(f"{role}/home.html", **data)


@bp.get("/announcements")
@role_required()
def announcements():
    return render_template("announcements.html", items=query(_ANNOUNCEMENTS))


@bp.get("/announcements/<int:item_id>")
@role_required()
def announcement(item_id):
    item = one_or_404(
        "SELECT a.*, u.name AS author FROM announcements a JOIN users u ON u.id = a.author_id WHERE a.id = ?", item_id
    )
    return render_template("announcement.html", item=item)


@bp.get("/courses/<int:section_id>")
@role_required()
def course(section_id):
    one_or_404("SELECT id FROM sections WHERE id = ?", section_id)
    return render_template("course.html", section=courses.get_section(section_id))


@bp.route("/profile", methods=["GET", "POST"])
@role_required()
def profile():
    if request.method == "POST":
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        if email and not re.fullmatch(r"[^@\s]{1,64}@[^@\s]+\.[^@\s]+", email) or len(email) > 200:
            flash("電子郵件格式不正確。", "error")
        elif phone and not re.fullmatch(r"[0-9+\-#() ]{6,20}", phone):
            flash("電話只能包含數字與 + - # ( )，長度 6 到 20。", "error")
        else:
            execute("UPDATE users SET email = ?, phone = ? WHERE id = ?", email, phone, g.user["id"])
            flash("聯絡資料已更新。", "ok")
            return redirect(url_for("main.profile"))
    person = one(
        "SELECT u.*, d.name AS department, a.name AS advisor FROM users u"
        " LEFT JOIN departments d ON d.id = u.department_id LEFT JOIN users a ON a.id = u.advisor_id WHERE u.id = ?",
        g.user["id"],
    )
    return render_template("profile.html", person=person)
