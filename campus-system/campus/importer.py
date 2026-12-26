"""從 CSV 匯入開課資料，讓排課助手能用真實課表。

真實課表常有合開課程、共用教室等情況，所以匯入時不檢查教師與教室衝突。
"""

import csv
import io
import re
import secrets

from werkzeug.security import generate_password_hash

from .courses import write_section
from .db import execute, log, one, transaction
from .rules import RuleError
from .schedule import parse_times

COLUMNS = ("課號", "課名", "學分", "類別", "開課單位", "教師", "時間", "教室", "人數上限")
MAX_ROWS = 5000


def _decode(data):
    for encoding in ("utf-8-sig", "cp950"):  # 台灣的 Excel 常存成 Big5
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise RuleError("無法辨識檔案編碼，請另存成 UTF-8 的 CSV。")


def _number(row, column, low, high):
    text = row[column]
    if not (text.isascii() and text.isdigit() and low <= int(text) <= high):
        raise RuleError(f"{column}「{text}」應為 {low} 到 {high} 的整數")
    return int(text)


def _department(name):
    row = one("SELECT id FROM departments WHERE name = ?", name)
    return row["id"] if row else execute("INSERT INTO departments (name) VALUES (?)", name).lastrowid


def _teacher(name, department_id):
    """用姓名找老師；找不到就建立一個停用、無法登入的帳號，只用來顯示姓名。"""
    row = one("SELECT id FROM users WHERE role = 'teacher' AND name = ? ORDER BY active DESC, id", name)
    if row:
        return row["id"]
    return execute(
        "INSERT INTO users (account, name, role, password_hash, active, department_id) VALUES (?, ?, 'teacher', ?, 0, ?)",
        "imp" + secrets.token_hex(5), name, _UNUSABLE, department_id,
    ).lastrowid  # fmt: skip


_UNUSABLE = generate_password_hash(secrets.token_urlsafe(32))


def _course(row, department_id):
    found = one("SELECT id, name FROM courses WHERE code = ?", row["課號"])
    if found:
        if found["name"] != row["課名"]:
            raise RuleError(f"課號 {row['課號']} 已是「{found['name']}」，與「{row['課名']}」不同")
        return found["id"]
    if row["類別"] not in ("必修", "選修", "通識"):
        raise RuleError(f"類別「{row['類別']}」應為必修、選修或通識")
    return execute(
        "INSERT INTO courses (code, name, credits, department_id, category) VALUES (?, ?, ?, ?, ?)",
        row["課號"], row["課名"], _number(row, "學分", 0, 10), department_id, row["類別"],
    ).lastrowid  # fmt: skip


def _import_row(semester_id, row):
    for column in ("課名", "開課單位", "教師"):
        if not row[column] or len(row[column]) > 60:
            raise RuleError(f"{column}空白或太長")
    if not re.fullmatch(r"[A-Z0-9]{3,12}", row["課號"]):
        raise RuleError(f"課號「{row['課號']}」應為 3 到 12 個英文字母或數字")
    department_id = _department(row["開課單位"])
    course_id, teacher_id = _course(row, department_id), _teacher(row["教師"], department_id)
    times = parse_times(row["時間"])
    same = one(
        "SELECT 1 FROM sections s WHERE course_id = ? AND semester_id = ? AND teacher_id = ?"
        " AND (SELECT COUNT(*) FROM section_times t WHERE t.section_id = s.id) = ?"
        " AND (SELECT COUNT(*) FROM section_times t WHERE t.section_id = s.id"
        f" AND (weekday * 100 + period) IN ({','.join(str(day * 100 + p) for day, p in times)})) = ?",
        course_id, semester_id, teacher_id, len(times), len(times),
    )  # fmt: skip
    if same:
        return False
    write_section(
        None, course_id=course_id, semester_id=semester_id, teacher_id=teacher_id, room=row["教室"][:20] or "未定",
        capacity=_number(row, "人數上限", 1, 500), times=times, syllabus="", check_conflicts=False,
    )  # fmt: skip
    return True


def import_csv(semester_id, data):
    """整批匯入；任何一列有錯就全部不匯入，並指出是第幾列。"""
    reader = csv.DictReader(io.StringIO(_decode(data), newline=""))
    missing = [column for column in COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        raise RuleError(f"CSV 缺少欄位：{'、'.join(missing)}。")
    result = {"added": 0, "skipped": 0}
    with transaction():
        for number, raw in enumerate(reader, 2):
            if number > MAX_ROWS + 1:
                raise RuleError(f"一次最多匯入 {MAX_ROWS} 筆，請分批。")
            row = {column: (raw[column] or "").strip() for column in COLUMNS}
            row["課號"] = row["課號"].upper()
            try:
                added = _import_row(semester_id, row)
            except RuleError as error:
                raise RuleError(f"第 {number} 列：{str(error).rstrip('。')}。沒有匯入任何資料。") from None
            result["added" if added else "skipped"] += 1
        log("匯入課程", f"新增 {result['added']} 筆")
    return result
