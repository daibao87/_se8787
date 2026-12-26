"""示範資料。人名、課程與成績都是虛構的；學期會依執行當天自動推算。"""

import random
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from .clock import now, stamp
from .courses import save_section
from .db import execute, one, query
from .schedule import parse_times

DEMO_PASSWORD = "demo1234"

DEPARTMENTS = [  # 名稱, 必修, 選修, 通識 畢業學分
    ("資訊工程學系", 60, 40, 28),
    ("企業管理學系", 60, 40, 28),
    ("觀光管理學系", 60, 40, 28),
    ("通識教育中心", 0, 0, 0),
]

TEACHERS = [
    ("t001", "許承翰", 1), ("t002", "蔡宜庭", 1), ("t003", "翁柏宇", 1), ("t004", "楊淑芬", 2),
    ("t005", "董文傑", 3), ("t006", "李雅筑", 4), ("t007", "黃志明", 4), ("t008", "陳怡君", 4),
]  # fmt: skip

COURSES = [  # 課號, 名稱, 學分, 系所, 類別, 先修
    ("CS101", "計算機概論", 3, 1, "必修", None),
    ("CS102", "程式設計（一）", 3, 1, "必修", None),
    ("CS103", "程式設計（二）", 3, 1, "必修", "CS102"),
    ("CS104", "離散數學", 3, 1, "必修", None),
    ("CS201", "資料結構", 3, 1, "必修", "CS103"),
    ("CS202", "計算機組織", 3, 1, "必修", None),
    ("CS203", "演算法", 3, 1, "必修", "CS201"),
    ("CS204", "機率與統計", 3, 1, "必修", None),
    ("CS205", "線性代數", 3, 1, "必修", None),
    ("CS301", "作業系統", 3, 1, "必修", "CS202"),
    ("CS302", "計算機網路", 3, 1, "必修", None),
    ("CS303", "資料庫系統", 3, 1, "必修", "CS201"),
    ("CS304", "軟體工程", 3, 1, "必修", None),
    ("CS311", "網頁程式設計", 3, 1, "選修", None),
    ("CS312", "人工智慧導論", 3, 1, "選修", "CS203"),
    ("CS313", "系統程式", 3, 1, "選修", "CS202"),
    ("CS314", "資訊安全", 3, 1, "選修", "CS302"),
    ("CS315", "行動應用開發", 3, 1, "選修", None),
    ("CS321", "雲端運算實務", 3, 1, "選修", None),
    ("CS401", "編譯器設計", 3, 1, "選修", "CS304"),
    ("BA101", "管理學", 3, 2, "必修", None),
    ("BA102", "經濟學", 3, 2, "必修", None),
    ("BA201", "行銷管理", 3, 2, "必修", "BA101"),
    ("BA301", "財務管理", 3, 2, "必修", None),
    ("TM101", "觀光學概論", 3, 3, "必修", None),
    ("TM201", "旅館管理", 3, 3, "必修", None),
    ("TM301", "島嶼生態旅遊", 3, 3, "選修", None),
    ("GE101", "閩南文化導論", 2, 4, "通識", None),
    ("GE102", "大學國文", 2, 4, "通識", None),
    ("GE103", "大學英文", 2, 4, "通識", None),
    ("GE104", "海洋科學概論", 2, 4, "通識", None),
    ("GE105", "哲學思考", 2, 4, "通識", None),
    ("GE106", "島嶼歷史與文化", 2, 4, "通識", None),
    ("GE107", "體育：羽球", 1, 4, "通識", None),
    ("GE108", "藝術欣賞", 2, 4, "通識", None),
]

# 與本學期的距離 -> [(課號, 教師, 教室, 時間, 人數上限)]
SECTIONS = {
    -4: [
        ("CS101", "t001", "理工 201", "一234", 50), ("CS102", "t002", "理工 305", "二234", 50),
        ("CS104", "t003", "理工 201", "三234", 50), ("GE102", "t006", "綜合 101", "四34", 60),
        ("GE103", "t007", "綜合 102", "五34", 60),
    ],
    -3: [
        ("CS103", "t002", "理工 305", "一234", 50), ("CS202", "t001", "理工 201", "二234", 50),
        ("GE101", "t006", "綜合 101", "三34", 60), ("BA101", "t004", "管理 203", "三567", 60),
        ("GE104", "t007", "綜合 102", "四34", 60),
    ],
    -2: [
        ("CS201", "t002", "理工 305", "一234", 50), ("CS204", "t003", "理工 201", "二234", 50),
        ("GE105", "t006", "綜合 101", "三34", 60), ("TM101", "t005", "管理 105", "四567", 60),
    ],
    -1: [
        ("CS203", "t002", "理工 201", "一234", 50), ("CS315", "t003", "理工 305", "二234", 40),
        ("BA102", "t004", "管理 203", "三567", 60), ("CS205", "t001", "理工 201", "四234", 50),
    ],
    0: [
        ("CS301", "t001", "理工 201", "一234", 50), ("CS302", "t003", "理工 201", "二234", 50),
        ("CS313", "t001", "理工 305", "三567", 40), ("CS311", "t002", "理工 305", "四234", 40),
        ("GE108", "t006", "綜合 101", "三34", 60), ("GE106", "t007", "綜合 102", "五34", 60),
        ("GE107", "t008", "體育館", "二78", 30), ("BA301", "t004", "管理 203", "一567", 60),
        ("BA201", "t004", "管理 203", "二567", 60), ("TM201", "t005", "管理 105", "四567", 50),
    ],
    1: [
        ("CS303", "t002", "理工 201", "一234", 50), ("CS304", "t001", "理工 201", "二234", 50),
        ("CS312", "t003", "理工 305", "三234", 45), ("CS314", "t001", "理工 201", "四234", 45),
        ("CS204", "t003", "理工 201", "三567", 50), ("CS321", "t002", "理工 305", "二ABC", 40),
        ("CS401", "t001", "理工 201", "五234", 30), ("CS203", "t002", "理工 201", "四567", 50),
        ("BA101", "t004", "管理 203", "三234", 60), ("BA301", "t004", "管理 203", "四567", 60),
        ("TM301", "t005", "管理 105", "五567", 8), ("TM101", "t005", "管理 105", "二567", 60),
        ("GE105", "t006", "綜合 101", "一78", 60), ("GE106", "t007", "綜合 102", "二78", 60),
        ("GE102", "t006", "綜合 101", "五34", 60), ("GE107", "t008", "體育館", "三89", 30),
        ("GE104", "t007", "綜合 102", "四78", 60), ("CS303", "t002", "理工 305", "五234", 40),
        ("CS312", "t003", "理工 201", "一567", 45), ("CS314", "t001", "理工 305", "二567", 45),
        ("GE106", "t007", "綜合 102", "三67", 60),
    ],
}  # fmt: skip

STUDENTS = {  # 系所編號: 姓名；第一位是示範帳號
    1: ["林子晴", "王冠宇", "張家瑜", "吳承恩", "劉品妤", "鄭宇軒", "謝佳穎", "洪立群", "郭思妤", "曾柏翰"],
    2: ["邱詩涵", "廖俊傑", "賴怡萱", "徐浩然", "周郁婷", "葉庭瑋"],
    3: ["蘇雅婷", "莊凱文", "呂欣怡", "江宗翰", "何佩珊"],
}

ANNOUNCEMENTS = [
    ("教務", 1, "{next} 學期選課開始", "選課期間為 {open} 至 {close}。\n\n每學期至少 16 學分，最多 25 學分。請留意先修課程與衝堂規定；熱門課程額滿後不再加開。"),
    ("教務", 0, "{current} 學期成績登錄時程", "請授課教師於期末考後一週內送出成績。成績送出後學生即可查詢，如需更正請洽教務處。"),
    ("學務", 0, "期末考週請假規定", "考試週請假須於考前提出申請並檢附證明。病假可於返校後三日內補辦。"),
    ("總務", 0, "圖書館延長開放時間", "期末考前兩週，圖書館自習室開放至晚上十一點。"),
    ("活動", 0, "寒假服務學習團招募", "前往離島國小辦理程式營隊，為期五天，名額 20 人。有意參加者請至學務處報名。"),
]  # fmt: skip


def _shift(year, term, offset):
    index = year * 2 + (term - 1) + offset
    return index // 2, index % 2 + 1


def _current_term():
    """8 月到隔年 1 月是第 1 學期，2 月到 7 月是第 2 學期（民國學年度）。"""
    today = now()
    if today.month >= 8:
        return today.year - 1911, 1
    return today.year - 1912, 1 if today.month == 1 else 2


def _dates(year, term):
    """開學日取 9 月或 2 月的第三個星期一，一學期 16 週。"""
    first = date(year + 1911, 9, 1) if term == 1 else date(year + 1912, 2, 1)
    start = first + timedelta(days=(7 - first.weekday()) % 7 + 14)
    return start.isoformat(), (start + timedelta(weeks=16, days=-3)).isoformat()


def seed():
    rng = random.Random(42)
    today = now()
    password = generate_password_hash(DEMO_PASSWORD)

    for row in DEPARTMENTS:
        execute(
            "INSERT INTO departments (name, need_required, need_elective, need_general) VALUES (?, ?, ?, ?)", *row
        )
    add_user = (
        "INSERT INTO users (account, name, role, password_hash, department_id, admission_year, advisor_id, email)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
    )
    execute(add_user, "admin", "教務處", "admin", password, None, None, None, "admin@example.edu")
    teachers = {
        account: execute(
            add_user, account, name, "teacher", password, department, None, None, f"{account}@example.edu"
        ).lastrowid
        for account, name, department in TEACHERS
    }

    current = _current_term()
    semesters = {}
    for offset in range(-4, 2):
        year, term = _shift(*current, offset)
        opens = today + timedelta(days=-3 + 182 * (offset - 1))
        semesters[offset] = execute(
            "INSERT INTO semesters (year, term, is_current, starts_on, ends_on, enroll_open, enroll_close)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            year, term, int(offset == 0), *_dates(year, term),
            stamp(opens.replace(hour=9, minute=0)), stamp((opens + timedelta(days=21)).replace(hour=17, minute=0)),
        ).lastrowid  # fmt: skip

    admission = _shift(*current, -4)[0]
    students = {
        department: [
            execute(
                add_user, f"s{admission}{department}{number:02d}", name, "student", password, department, admission,
                teachers[{1: "t001", 2: "t004", 3: "t005"}[department]], f"s{admission}{department}{number:02d}@example.edu",
            ).lastrowid
            for number, name in enumerate(names, 1)
        ]
        for department, names in STUDENTS.items()
    }  # fmt: skip
    demo = students[1][0]

    course_ids = {}
    for code, name, credits, department, category, prerequisite in COURSES:
        course_ids[code] = execute(
            "INSERT INTO courses (code, name, credits, department_id, category, prerequisite_id) VALUES (?, ?, ?, ?, ?, ?)",
            code, name, credits, department, category, course_ids.get(prerequisite),
        ).lastrowid  # fmt: skip

    everyone = [student for group in students.values() for student in group]
    for offset, rows in SECTIONS.items():
        opened = set()
        for code, teacher, room, times, capacity in rows:
            section = save_section(
                None,
                course_id=course_ids[code],
                semester_id=semesters[offset],
                teacher_id=teachers[teacher],
                room=room,
                capacity=capacity,
                times=parse_times(times),
                syllabus="教學方式：講授與實作並重。\n評量方式：平時作業 40%、期中考 30%、期末報告 30%。",
            )
            if offset == 1 and code in opened:
                continue  # 同一門課的第二班，先不放學生
            opened.add(code)
            for student in _who_takes(code, offset, students, everyone):
                score = _score(code, offset, student == demo, rng)
                execute(
                    "INSERT INTO enrollments (section_id, student_id, score, created_at) VALUES (?, ?, ?, ?)",
                    section, student, score, stamp(today - timedelta(days=2)),
                )  # fmt: skip
            if offset < 0:
                submitted = stamp(today + timedelta(days=182 * offset))
                execute("UPDATE sections SET grades_submitted_at = ? WHERE id = ?", submitted, section)

    _add_leaves(students, teachers, demo, today)
    admin = one("SELECT id FROM users WHERE role = 'admin'")["id"]
    opening = one("SELECT * FROM semesters WHERE id = ?", semesters[1])
    names = {
        "current": "{}-{}".format(*current),
        "next": f"{opening['year']}-{opening['term']}",
        "open": opening["enroll_open"],
        "close": opening["enroll_close"],
    }
    for age, (category, pinned, title, body) in enumerate(ANNOUNCEMENTS):
        execute(
            "INSERT INTO announcements (title, body, category, pinned, author_id, published_at) VALUES (?, ?, ?, ?, ?, ?)",
            title.format(**names), body.format(**names), category, pinned, admin,
            stamp(today - timedelta(days=age * 3 + 1)),
        )  # fmt: skip


def _who_takes(code, offset, students, everyone):
    if offset == 1:  # 選課進行中：島嶼生態旅遊已額滿，示範學生只選了兩門
        if code == "TM301":
            return students[3] + students[2][:3]
        if code in ("CS303", "CS304"):
            return students[1][:7]
        if code in ("CS312", "CS314"):
            return students[1][3:8]
        return []
    if code.startswith("GE"):
        return everyone
    if code.startswith("CS"):
        return students[1]
    own = students[2] if code.startswith("BA") else students[3]
    return own + (students[1] if offset < 0 else [])  # 資工系過去曾跨系選修


def _score(code, offset, is_demo, rng):
    if offset < 0:
        return 52 if is_demo and code == "CS204" else rng.randint(62, 97)
    if offset == 0 and code == "CS313":  # 老師已登錄一部分但尚未送出
        return rng.choice([None, rng.randint(65, 95)])
    return None


def _add_leaves(students, teachers, demo, today):
    def day(offset):
        return (today + timedelta(days=offset)).date().isoformat()

    rows = [
        (demo, "病假", day(-20), day(-19), "感冒發燒，附診所證明。", "已核准", "請多休息。"),
        (demo, "事假", day(5), day(5), "家中有事需返回台灣本島。", "待審核", ""),
        (students[1][2], "公假", day(7), day(9), "代表學校參加程式設計競賽。", "待審核", ""),
        (students[1][4], "事假", day(-9), day(-9), "個人因素。", "未核准", "請補充具體事由後重新申請。"),
    ]
    for student, kind, start, end, reason, status, note in rows:
        reviewed = status != "待審核"
        execute(
            "INSERT INTO leaves (student_id, kind, start_date, end_date, reason, status, review_note, reviewer_id,"
            " reviewed_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            student, kind, start, end, reason, status, note, teachers["t001"] if reviewed else None,
            stamp(today - timedelta(days=1)) if reviewed else None, stamp(today - timedelta(days=2)),
        )  # fmt: skip


def demo_accounts():
    """登入頁顯示的示範帳號：每種身分各一個。"""
    return query(
        "SELECT account, role FROM users WHERE id IN (SELECT MIN(id) FROM users GROUP BY role)"
        " ORDER BY role = 'admin', role = 'teacher'"
    )
