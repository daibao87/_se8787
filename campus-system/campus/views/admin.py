"""管理員功能：公告、使用者、開課、學期設定、操作紀錄。"""

import re
import secrets
import sqlite3
from datetime import date, datetime

from flask import Blueprint, flash, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from .. import courses, grades, importer, schedule
from ..clock import now, stamp
from ..db import execute, log, one, one_or_404, query, transaction
from ..rules import RuleError
from ..security import role_required
from . import attempt

bp = Blueprint("admin", __name__, url_prefix="/admin")

CATEGORIES = ("教務", "學務", "總務", "活動")


def _text(name, label, limit):
    value = request.form.get(name, "").strip()
    if not value or len(value) > limit:
        raise RuleError(f"請填寫{label}（{limit} 字以內）。")
    return value


def _number(name, label, low, high):
    value = request.form.get(name, type=int)
    if value is None or not low <= value <= high:
        raise RuleError(f"{label}請填 {low} 到 {high} 的數字。")
    return value


def _departments():
    return query("SELECT id, name FROM departments ORDER BY id")


def _teachers(keep=None):
    """在職教師；keep 是目前的授課教師，即使帳號已停用（例如由 CSV 匯入）也要列出。"""
    return query(
        "SELECT id, name, account FROM users WHERE role = 'teacher' AND (active = 1 OR id = ?) ORDER BY account", keep
    )


# ---- 公告 ----


@bp.route("/announcements/new", methods=["GET", "POST"])
@bp.route("/announcements/<int:item_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def announcement_form(item_id=None):
    item = one_or_404("SELECT * FROM announcements WHERE id = ?", item_id) if item_id else None

    def save():
        title, body = _text("title", "標題", 100), _text("body", "內容", 5000)
        category = request.form.get("category")
        if category not in CATEGORIES:
            raise RuleError("請選擇分類。")
        pinned = int("pinned" in request.form)
        if item:
            execute(
                "UPDATE announcements SET title=?, body=?, category=?, pinned=? WHERE id=?",
                title, body, category, pinned, item_id,
            )  # fmt: skip
        else:
            execute(
                "INSERT INTO announcements (title, body, category, pinned, author_id, published_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                title, body, category, pinned, g.user["id"], stamp(),
            )  # fmt: skip
        log("修改公告" if item else "發布公告", title)

    if request.method == "POST" and attempt(save, success="公告已更新。" if item else "公告已發布。"):
        return redirect(url_for("main.announcements"))
    return render_template("admin/announcement_form.html", item=item, categories=CATEGORIES)


@bp.post("/announcements/<int:item_id>/delete")
@role_required("admin")
def announcement_delete(item_id):
    item = one_or_404("SELECT title FROM announcements WHERE id = ?", item_id)
    execute("DELETE FROM announcements WHERE id = ?", item_id)
    log("刪除公告", item["title"])
    flash("公告已刪除。", "ok")
    return redirect(url_for("main.announcements"))


# ---- 使用者 ----


@bp.get("/users")
@role_required("admin")
def users():
    keyword, role = request.args.get("q", "").strip()[:50], request.args.get("role", "")
    rows = query(
        "SELECT u.*, d.name AS department FROM users u LEFT JOIN departments d ON d.id = u.department_id"
        " WHERE (? = '' OR instr(lower(u.account), lower(?)) OR instr(u.name, ?)) AND (? = '' OR u.role = ?)"
        " ORDER BY u.role, u.account LIMIT 201",
        keyword, keyword, keyword, role, role,
    )  # fmt: skip
    return render_template("admin/users.html", users=rows[:200], more=len(rows) > 200)


def _new_password():
    # 去掉容易看錯的字元（0/O、1/l/I）
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))


@bp.route("/users/new", methods=["GET", "POST"])
@role_required("admin")
def user_new():
    password = _new_password()

    def save():
        account = request.form.get("account", "").strip().lower()
        if not re.fullmatch(r"[a-z0-9]{3,20}", account):
            raise RuleError("帳號請用 3 到 20 個英文字母或數字。")
        name, role = _text("name", "姓名", 50), request.form.get("role")
        if role not in ("student", "teacher", "admin"):
            raise RuleError("請選擇身分。")
        department = admission = advisor = None
        if role != "admin":
            department = request.form.get("department", type=int)
            if not one("SELECT 1 FROM departments WHERE id = ?", department):
                raise RuleError("請選擇系所。")
        if role == "student":
            admission = _number("admission_year", "入學學年度", 80, 200)
            advisor = request.form.get("advisor", type=int)
            if not one("SELECT 1 FROM users WHERE id = ? AND role = 'teacher'", advisor):
                raise RuleError("請選擇導師。")
        try:
            execute(
                "INSERT INTO users (account, name, role, password_hash, must_change_password, department_id,"
                " admission_year, advisor_id) VALUES (?, ?, ?, ?, 1, ?, ?, ?)",
                account, name, role, generate_password_hash(password), department, admission, advisor,
            )  # fmt: skip
        except sqlite3.IntegrityError:
            raise RuleError(f"帳號 {account} 已經存在。") from None
        log("新增使用者", f"{account} {name}")
        return account

    def message(account):
        return f"已新增 {account}，初始密碼是 {password}。請現在記下，之後不會再顯示。"

    if request.method == "POST" and attempt(save, success=message):
        return redirect(url_for("admin.users"))
    return render_template("admin/user_form.html", departments=_departments(), teachers=_teachers())


@bp.post("/users/<int:user_id>/reset")
@role_required("admin")
def user_reset(user_id):
    user = one_or_404("SELECT * FROM users WHERE id = ?", user_id)
    if user["id"] == g.user["id"]:
        flash("要變更自己的密碼，請用「修改密碼」。", "error")
        return redirect(url_for("admin.users"))
    password = _new_password()
    execute(
        "UPDATE users SET password_hash = ?, must_change_password = 1, session_version = session_version + 1"
        " WHERE id = ?",
        generate_password_hash(password), user_id,
    )  # fmt: skip
    log("重設密碼", user["account"])
    flash(f"{user['account']} 的新密碼是 {password}。請現在記下，之後不會再顯示。", "ok")
    return redirect(url_for("admin.users", q=user["account"]))


@bp.post("/users/<int:user_id>/toggle")
@role_required("admin")
def user_toggle(user_id):
    user = one_or_404("SELECT * FROM users WHERE id = ?", user_id)
    if user["id"] == g.user["id"]:
        flash("不能停用自己的帳號。", "error")
    else:
        execute("UPDATE users SET active = 1 - active WHERE id = ?", user_id)
        action = "停用帳號" if user["active"] else "啟用帳號"
        log(action, user["account"])
        flash(f"已{action} {user['account']}。", "ok")
    return redirect(url_for("admin.users", q=user["account"]))


# ---- 開課 ----


@bp.get("/sections")
@role_required("admin")
def sections():
    semesters = courses.semesters()
    chosen = request.args.get("semester", type=int)
    semester = next((s for s in semesters if s["id"] == chosen), None) or courses.current_semester()
    rows = courses.find_sections("s.semester_id = ?", semester["id"])
    return render_template("admin/sections.html", semesters=semesters, semester=semester, sections=rows)


@bp.route("/sections/new", methods=["GET", "POST"])
@bp.route("/sections/<int:section_id>/edit", methods=["GET", "POST"])
@role_required("admin")
def section_form(section_id=None):
    if section_id:
        one_or_404("SELECT id FROM sections WHERE id = ?", section_id)
    section = courses.get_section(section_id) if section_id else None

    def save():
        ids = {key: request.form.get(key, type=int) for key in ("course", "semester", "teacher")}
        if not one("SELECT 1 FROM courses WHERE id = ?", ids["course"]):
            raise RuleError("請選擇課程。")
        if not one("SELECT 1 FROM semesters WHERE id = ?", ids["semester"]):
            raise RuleError("請選擇學期。")
        if not one("SELECT 1 FROM users WHERE id = ? AND role = 'teacher'", ids["teacher"]):
            raise RuleError("請選擇授課教師。")
        saved = courses.save_section(
            section_id,
            course_id=ids["course"],
            semester_id=ids["semester"],
            teacher_id=ids["teacher"],
            room=_text("room", "教室", 20),
            capacity=_number("capacity", "人數上限", 1, 500),
            times=schedule.parse_times(request.form.get("times", "")),
            syllabus=request.form.get("syllabus", "").strip()[:5000],
        )
        log("修改開課" if section_id else "新增開課", courses.get_section(saved)["name"])

    if request.method == "POST" and attempt(save, success="開課資料已儲存。"):
        return redirect(url_for("admin.sections", semester=request.form.get("semester", type=int)))
    return render_template(
        "admin/section_form.html",
        section=section,
        courses=query("SELECT id, code, name FROM courses ORDER BY code"),
        semesters=courses.semesters(),
        teachers=_teachers(section["teacher_id"] if section else None),
    )


@bp.post("/sections/<int:section_id>/<action>")
@role_required("admin")
def section_action(section_id, action):
    one_or_404("SELECT id FROM sections WHERE id = ?", section_id)
    section = courses.get_section(section_id)

    def cancel():
        if section["grades_submitted_at"]:
            raise RuleError("成績已送出的課不能停開。")
        execute("UPDATE sections SET cancelled = 1 WHERE id = ?", section_id)
        log("停開課程", f"{section['code']} {section['name']}")

    if action == "cancel":
        attempt(cancel, success=f"「{section['name']}」已停開，並從學生課表移除。")
    elif action == "reopen-grades":
        attempt(grades.reopen, section_id, success=f"「{section['name']}」的成績已退回給老師更正。")
    return redirect(url_for("admin.sections", semester=section["semester_id"]))


@bp.route("/courses/new", methods=["GET", "POST"])
@role_required("admin")
def course_new():
    def save():
        code = request.form.get("code", "").strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{3,12}", code):
            raise RuleError("課號請用 3 到 12 個英文字母或數字。")
        category = request.form.get("category")
        if category not in ("必修", "選修", "通識"):
            raise RuleError("請選擇類別。")
        department = request.form.get("department", type=int)
        if not one("SELECT 1 FROM departments WHERE id = ?", department):
            raise RuleError("請選擇開課單位。")
        prerequisite = request.form.get("prerequisite", type=int)
        if prerequisite and not one("SELECT 1 FROM courses WHERE id = ?", prerequisite):
            raise RuleError("找不到指定的先修課程。")
        name, credits = _text("name", "課程名稱", 60), _number("credits", "學分", 0, 10)
        try:
            execute(
                "INSERT INTO courses (code, name, credits, department_id, category, prerequisite_id)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                code, name, credits, department, category, prerequisite,
            )  # fmt: skip
        except sqlite3.IntegrityError:
            raise RuleError(f"課號 {code} 已經存在。") from None
        log("新增課程", f"{code} {name}")

    if request.method == "POST" and attempt(save, success="課程已新增，接著可以安排開課。"):
        return redirect(url_for("admin.section_form"))
    return render_template(
        "admin/course_form.html",
        departments=_departments(),
        courses=query("SELECT id, code, name FROM courses ORDER BY code"),
    )


@bp.route("/import", methods=["GET", "POST"])
@role_required("admin")
def import_courses():
    semesters = courses.semesters()

    def save():
        semester = one("SELECT * FROM semesters WHERE id = ?", request.form.get("semester", type=int))
        upload = request.files.get("file")
        if semester is None or not upload:
            raise RuleError("請選擇學期與 CSV 檔案。")
        return importer.import_csv(semester["id"], upload.read())

    def message(result):
        skipped = f"，略過 {result['skipped']} 筆已存在的資料" if result["skipped"] else ""
        return f"已匯入 {result['added']} 門開課{skipped}。"

    if request.method == "POST" and attempt(save, success=message):
        return redirect(url_for("admin.sections", semester=request.form.get("semester", type=int)))
    return render_template("admin/import.html", semesters=semesters, columns=importer.COLUMNS)


# ---- 學期 ----


def _moment(name, label):
    text = request.form.get(name, "")
    try:
        return stamp(datetime.strptime(text, "%Y-%m-%dT%H:%M"))
    except ValueError:
        raise RuleError(f"請填寫{label}。") from None


def _day(name, label):
    try:
        return date.fromisoformat(request.form.get(name, "")).isoformat()
    except ValueError:
        raise RuleError(f"請填寫{label}。") from None


@bp.route("/semesters", methods=["GET", "POST"])
@role_required("admin")
def semesters():
    def save():
        semester_id = request.form.get("id", type=int)
        row = one("SELECT * FROM semesters WHERE id = ?", semester_id)
        if row is None:
            raise RuleError("找不到這個學期。")
        start, end = _moment("enroll_open", "選課開始時間"), _moment("enroll_close", "選課截止時間")
        if end <= start:
            raise RuleError("選課截止時間要晚於開始時間。")
        other = one(
            "SELECT year, term FROM semesters WHERE id != ? AND enroll_open < ? AND enroll_close > ?",
            semester_id, end, start,
        )  # fmt: skip
        if other:
            raise RuleError(f"與 {other['year']}-{other['term']} 學期的選課期間重疊。")
        first, last = _day("starts_on", "開學日"), _day("ends_on", "學期最後一天")
        if last <= first:
            raise RuleError("學期最後一天要晚於開學日。")
        low, high = _number("min_credits", "學分下限", 0, 40), _number("max_credits", "學分上限", 1, 40)
        if low > high:
            raise RuleError("學分下限不能高於上限。")
        execute(
            "UPDATE semesters SET starts_on=?, ends_on=?, enroll_open=?, enroll_close=?, min_credits=?, max_credits=?"
            " WHERE id=?",
            first, last, start, end, low, high, semester_id,
        )  # fmt: skip
        log("修改學期設定", f"{row['year']}-{row['term']}")

    if request.method == "POST":
        attempt(save, success="學期設定已儲存。")
        return redirect(url_for("admin.semesters"))
    return render_template("admin/semesters.html", semesters=courses.semesters(), moment=stamp(now()))


@bp.post("/semesters/new")
@role_required("admin")
def semester_new():
    last = courses.semesters()[0]
    year, term = (last["year"], 2) if last["term"] == 1 else (last["year"] + 1, 1)
    execute("INSERT INTO semesters (year, term) VALUES (?, ?)", year, term)
    log("新增學期", f"{year}-{term}")
    flash(f"已新增 {year}-{term} 學期，請設定選課期間。", "ok")
    return redirect(url_for("admin.semesters"))


@bp.post("/semesters/<int:semester_id>/current")
@role_required("admin")
def semester_current(semester_id):
    row = one_or_404("SELECT * FROM semesters WHERE id = ?", semester_id)
    with transaction():
        execute("UPDATE semesters SET is_current = 0 WHERE is_current = 1")
        execute("UPDATE semesters SET is_current = 1 WHERE id = ?", semester_id)
        log("切換本學期", f"{row['year']}-{row['term']}")
    flash(f"本學期已切換為 {row['year']}-{row['term']}。", "ok")
    return redirect(url_for("admin.semesters"))


@bp.get("/log")
@role_required("admin")
def audit():
    rows = query(
        "SELECT l.*, u.name, u.account FROM audit_log l LEFT JOIN users u ON u.id = l.user_id"
        " ORDER BY l.id DESC LIMIT 200"
    )
    return render_template("admin/log.html", rows=rows)
