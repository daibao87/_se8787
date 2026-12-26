"""學生功能：選課、課表、成績、畢業學分、請假。"""

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for

from .. import courses, enrollment, grades, leaves, planner, schedule
from ..clock import now
from ..db import one, one_or_404, query
from ..ics import calendar
from ..rules import RuleError
from ..security import role_required
from . import attempt

bp = Blueprint("student", __name__, url_prefix="/student")


@bp.get("/enroll")
@role_required("student")
def enroll():
    semester = courses.enrolling_semester()
    if semester is None:
        return render_template("student/enroll_closed.html", upcoming=courses.upcoming_enrollment())

    where, args = ["s.semester_id = ?", "s.cancelled = 0"], [semester["id"]]
    keyword = request.args.get("q", "").strip()[:50]
    if keyword:
        # instr 沒有萬用字元，使用者輸入 % 或 _ 也只會當成一般文字
        where.append("(instr(lower(c.code), lower(?)) OR instr(lower(c.name), lower(?)) OR instr(t.name, ?))")
        args += [keyword] * 3
    if department := request.args.get("department", type=int):
        where.append("c.department_id = ?")
        args.append(department)
    if day := request.args.get("day", type=int):
        where.append("s.id IN (SELECT section_id FROM section_times WHERE weekday = ?)")
        args.append(day)

    state = enrollment.StudentState(g.user["id"], semester)
    rows = [
        {**section, "blocker": enrollment.blocker(section, state)}
        for section in courses.find_sections(" AND ".join(where), *args)
    ]
    if request.args.get("available"):
        rows = [row for row in rows if row["blocker"] in (None, "已選")]
    return render_template(
        "student/enroll.html",
        semester=semester,
        state=state,
        sections=rows,
        grid=schedule.build_grid(state.chosen),
        departments=query("SELECT id, name FROM departments ORDER BY id"),
    )


def _back_to_search():
    """加退選後回到原本的查詢條件。只接受已知的欄位，不會被導向外部網址。"""
    keys = ("q", "department", "day", "available")
    return redirect(url_for("student.enroll", **{k: request.args[k] for k in keys if request.args.get(k)}))


@bp.post("/enroll/<int:section_id>/add")
@role_required("student")
def add(section_id):
    attempt(enrollment.add, g.user["id"], section_id, success=lambda s: f"已加選「{s['name']}」。")
    return _back_to_search()


@bp.post("/enroll/<int:section_id>/drop")
@role_required("student")
def drop(section_id):
    attempt(enrollment.drop, g.user["id"], section_id, success=lambda s: f"已退選「{s['name']}」。")
    return _back_to_search()


@bp.get("/planner")
@role_required("student")
def plan():
    semester = courses.enrolling_semester()
    if semester is None:
        return render_template("student/enroll_closed.html", upcoming=courses.upcoming_enrollment())
    wanted = request.args.getlist("course", type=int)[: planner.MAX_COURSES + 1]
    result = None
    if wanted:
        try:
            result = planner.plan(
                g.user["id"], semester, wanted,
                avoid_early=bool(request.args.get("avoid_early")),
                free_day=request.args.get("free_day", type=int),
            )  # fmt: skip
        except RuleError as error:
            flash(str(error), "error")
    return render_template(
        "student/planner.html",
        semester=semester,
        choices=planner.choices(g.user["id"], semester),
        wanted=wanted,
        result=result,
    )


@bp.post("/planner/apply")
@role_required("student")
def apply_plan():
    ids = request.form.getlist("section", type=int)[: planner.MAX_COURSES]
    if attempt(enrollment.add_many, g.user["id"], ids, success=lambda added: f"已加選 {len(added)} 門課。"):
        return redirect(url_for("student.enroll"))
    return redirect(url_for("student.plan"))


@bp.get("/timetable/<int:semester_id>.ics")
@role_required("student")
def timetable_ics(semester_id):
    semester = one_or_404("SELECT * FROM semesters WHERE id = ?", semester_id)
    if not semester["starts_on"]:
        flash("這個學期還沒有設定開學日，暫時不能匯出。", "error")
        return redirect(url_for("student.timetable", semester=semester_id))
    return Response(
        calendar(courses.student_sections(g.user["id"], semester_id), semester),
        mimetype="text/calendar",
        headers={"Content-Disposition": f"attachment; filename=timetable-{semester['year']}-{semester['term']}.ics"},
    )


@bp.get("/timetable")
@role_required("student")
def timetable():
    available = query(
        "SELECT DISTINCT sem.* FROM semesters sem JOIN sections s ON s.semester_id = sem.id"
        " JOIN enrollments e ON e.section_id = s.id WHERE e.student_id = ? ORDER BY sem.year DESC, sem.term DESC",
        g.user["id"],
    )
    chosen = request.args.get("semester", type=int)
    semester = next((s for s in available if s["id"] == chosen), None) or courses.current_semester()
    sections = courses.student_sections(g.user["id"], semester["id"])
    return render_template(
        "student/timetable.html",
        semesters=available,
        semester=semester,
        sections=sections,
        grid=schedule.build_grid(sections),
        weekday=now().isoweekday() if semester["is_current"] else None,
    )


@bp.get("/grades")
@role_required("student")
def grade_report():
    department = one("SELECT name FROM departments WHERE id = ?", g.user["department_id"])
    return render_template("student/grades.html", report=grades.transcript(g.user), department=department)


@bp.get("/progress")
@role_required("student")
def progress():
    return render_template("student/progress.html", progress=grades.graduation_progress(g.user))


@bp.route("/leaves", methods=["GET", "POST"])
@role_required("student")
def leave_list():
    if request.method == "POST":
        form = request.form
        if attempt(
            leaves.apply, g.user, form.get("kind"), form.get("start", ""), form.get("end", ""), form.get("reason", ""),
            success="假單已送出，等待導師審核。",
        ):  # fmt: skip
            return redirect(url_for("student.leave_list"))
    return render_template("student/leaves.html", leaves=leaves.of_student(g.user["id"]), kinds=leaves.KINDS)


@bp.post("/leaves/<int:leave_id>/withdraw")
@role_required("student")
def withdraw(leave_id):
    attempt(leaves.withdraw, g.user["id"], leave_id, success="假單已撤回。")
    return redirect(url_for("student.leave_list"))
