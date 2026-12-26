"""用 Flask 測試客戶端跑完整流程。每個測試都有自己的資料庫。"""

import io
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from campus import create_app, db  # noqa: E402
from campus.db import execute, one  # noqa: E402
from campus.enrollment import add  # noqa: E402
from campus.rules import RuleError  # noqa: E402
from campus.schedule import build_grid, format_times, parse_times  # noqa: E402
from campus.seed import DEMO_PASSWORD, seed  # noqa: E402


class Browser:
    """模擬瀏覽器：自動帶上 CSRF token。"""

    def __init__(self, app, account=None):
        self.client = app.test_client()
        if account:
            self.login(account)

    def get(self, path):
        return self.client.get(path)

    def text(self, path):
        response = self.client.get(path, follow_redirects=True)
        assert response.status_code == 200, (path, response.status_code)
        return response.get_data(as_text=True)

    def post(self, path, data=None, **kwargs):
        with self.client.session_transaction() as session:
            token = session.get("csrf", "")
        response = self.client.post(path, data={"csrf_token": token, **(data or {})}, follow_redirects=True, **kwargs)
        return response.get_data(as_text=True)

    def login(self, account, password=DEMO_PASSWORD):
        self.client.get("/login")
        page = self.post("/login", {"account": account, "password": password})
        self.client.get("/profile")  # 登入後 session 會更新，重新取得 token
        return page


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.folder, ignore_errors=True)
        cls.template = os.path.join(cls.folder, "template.db")
        app = create_app({"DATABASE": cls.template, "SECRET_KEY": "test"})
        with app.app_context():
            db.create_tables()
            seed()

    def setUp(self):
        path = os.path.join(self.folder, f"{self.id()}.db")
        shutil.copy(self.template, path)
        self.app = create_app({"DATABASE": path, "SECRET_KEY": "test"})

    def value(self, sql, *args):
        with self.app.app_context():
            return one(sql, *args)[0]

    def change(self, sql, *args):
        with self.app.app_context():
            execute(sql, *args)

    def section(self, code, term="enroll", index=0):
        """依課號找開課編號。term 是 enroll（選課學期）或 current（本學期）。"""
        condition = "sem.is_current = 1" if term == "current" else "sem.id = (SELECT MAX(id) FROM semesters)"
        return self.value(
            f"SELECT s.id FROM sections s JOIN courses c ON c.id = s.course_id JOIN semesters sem ON sem.id = s.semester_id"
            f" WHERE c.code = ? AND {condition} ORDER BY s.id LIMIT 1 OFFSET {index}",
            code,
        )

    def user(self, account):
        return self.value("SELECT id FROM users WHERE account = ?", account)

    @property
    def student(self):
        return self.value("SELECT MIN(account) FROM users WHERE role = 'student'")


class AuthTests(Case):
    def test_login_logout(self):
        page = Browser(self.app).login(self.student, "wrong")
        self.assertIn("帳號或密碼不正確", page)
        browser = Browser(self.app, self.student)
        self.assertIn("林子晴", browser.text("/"))
        browser.post("/logout")
        self.assertEqual(browser.get("/").status_code, 302)

    def test_lockout(self):
        browser = Browser(self.app)
        for _ in range(5):
            browser.login(self.student, "wrong")
        self.assertIn("次數過多", browser.login(self.student))

    def test_csrf(self):
        browser = Browser(self.app, self.student)
        path = f"/student/enroll/{self.section('CS314')}/add"
        self.assertEqual(browser.client.post(path).status_code, 400)
        self.assertEqual(browser.client.post(path, data={"csrf_token": "x"}).status_code, 400)

    def test_role_boundaries(self):
        pages = {"student": "/student/grades", "teacher": "/teacher/sections", "admin": "/admin/users"}
        for account, own in ((self.student, "student"), ("t001", "teacher"), ("admin", "admin")):
            browser = Browser(self.app, account)
            for role, path in pages.items():
                with self.subTest(account=account, path=path):
                    self.assertEqual(browser.get(path).status_code, 200 if role == own else 403)
        self.assertEqual(Browser(self.app).get("/admin/users").status_code, 302)

    def test_password_change_logs_out_other_devices(self):
        one_device, other = Browser(self.app, self.student), Browser(self.app, self.student)
        data = {"old": DEMO_PASSWORD, "new": "new-secret", "again": "new-secret"}
        self.assertIn("密碼已更新", one_device.post("/password", data))
        self.assertEqual(one_device.get("/").status_code, 200)
        self.assertEqual(other.get("/").status_code, 302)

    def test_reset_password_must_be_changed(self):
        page = Browser(self.app, "admin").post(f"/admin/users/{self.user(self.student)}/reset")
        password = re.search(r"新密碼是 (\w+)", page)[1]
        browser = Browser(self.app)
        self.assertIn("修改密碼", browser.login(self.student, password))
        self.assertIn("/password", browser.get("/student/grades").location)

    def test_disabled_account(self):
        browser = Browser(self.app, self.student)
        Browser(self.app, "admin").post(f"/admin/users/{self.user(self.student)}/toggle")
        self.assertEqual(browser.get("/").status_code, 302)


class EnrollmentTests(Case):
    def setUp(self):
        super().setUp()
        self.browser = Browser(self.app, self.student)

    def add(self, code, index=0):
        return self.browser.post(f"/student/enroll/{self.section(code, index=index)}/add")

    def test_add_and_drop(self):
        self.assertIn("已加選「資訊安全」", self.add("CS314"))
        self.assertIn("已選 9 學分", self.browser.text("/student/enroll"))
        self.assertIn("已退選「資訊安全」", self.browser.post(f"/student/enroll/{self.section('CS314')}/drop"))

    def test_rules(self):
        self.assertIn("已修過並及格", self.add("CS203"))
        self.assertIn("須先修過「軟體工程」", self.add("CS401"))
        self.assertIn("人數已滿", self.add("TM301"))
        self.assertIn("已選同一門課的其他班", self.add("CS303", index=1))
        self.assertIn("已加選「機率與統計」", self.add("CS204"))  # 不及格的課可以重修
        self.assertIn("衝堂（三67）", self.add("GE106", index=1))

    def test_credit_limit(self):
        self.change("UPDATE semesters SET max_credits = 8")
        self.assertIn("超過 8 學分上限", self.add("CS314"))

    def test_closed_period(self):
        self.change("UPDATE semesters SET enroll_open = '2000-01-01 00:00', enroll_close = '2000-01-02 00:00'")
        self.assertIn("目前不是選課期間", self.add("CS314"))
        self.assertIn("目前不是選課期間", self.browser.text("/student/enroll"))

    def test_cannot_touch_other_semesters(self):
        section = self.section("CS301", "current")
        self.assertIn("不在目前的選課學期", self.browser.post(f"/student/enroll/{section}/drop"))
        self.assertIn("沒有開放選課", self.browser.post(f"/student/enroll/{self.section('BA201', 'current')}/add"))

    def test_last_seat_goes_to_one_student(self):
        section = self.section("CS321")
        self.change("UPDATE sections SET capacity = 1 WHERE id = ?", section)
        ids = [self.user(f"{self.student[:-2]}{number:02d}") for number in range(1, 9)]
        results = []

        def attempt(student_id):
            with self.app.test_request_context():
                try:
                    add(student_id, section)
                    results.append("ok")
                except RuleError as error:
                    results.append(str(error))

        threads = [threading.Thread(target=attempt, args=(i,)) for i in ids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(results.count("ok"), 1)
        self.assertEqual(sum("人數已滿" in r for r in results), 7)

    def test_search(self):
        page = self.browser.text("/student/enroll?q=cs31&available=1")
        self.assertIn("人工智慧導論", page)
        self.assertNotIn("財務管理", page)
        self.assertIn("沒有符合條件的課", self.browser.text("/student/enroll?q=%25"))


class PlannerTests(Case):
    def setUp(self):
        super().setUp()
        self.browser = Browser(self.app, self.student)

    def plan(self, *codes, extra=""):
        ids = [self.value("SELECT id FROM courses WHERE code = ?", code) for code in codes]
        return self.browser.text("/student/planner?" + "&".join(f"course={i}" for i in ids) + extra)

    def test_finds_and_applies_combination(self):
        page = self.plan("CS204", "CS312", "CS314", "CS401")
        self.assertIn("找到 4 種組合", page)
        self.assertIn("編譯器設計：須先修過「軟體工程」", page)
        first = page.split('<article class="plan">')[1]
        sections = re.findall(r'name="section" value="(\d+)"', first)
        self.assertIn("已加選 3 門課", self.browser.post("/student/planner/apply", {"section": sections}))

    def test_preferences(self):
        self.assertIn("在你想空下來的那一天", self.plan("CS204", extra="&free_day=3"))

    def test_conflicting_courses_leave_one_out(self):
        page = self.plan("CS204", "GE107", "CS312", "CS314", "BA301", "GE106")
        self.assertIn("共 21 學分", page)
        self.assertNotIn("放不下", page)

    def test_apply_is_all_or_nothing(self):
        sections = [self.section("CS314"), self.section("TM301")]
        self.assertIn("人數已滿", self.browser.post("/student/planner/apply", {"section": sections}))
        self.assertIn("已選 6 學分", self.browser.text("/student/enroll"))


class GradeTests(Case):
    def test_draft_submit_reopen(self):
        teacher, student = Browser(self.app, "t001"), Browser(self.app, self.student)
        section = self.section("CS301", "current")
        path = f"/teacher/sections/{section}"
        ids = re.findall(r'name="score-(\d+)"', teacher.text(path))
        scores = {f"score-{i}": "91" for i in ids}

        self.assertIn("沒有成績", teacher.post(path, {**scores, f"score-{ids[0]}": "", "action": "submit"}))
        page = teacher.post(path, {**scores, f"score-{ids[0]}": "101", "action": "save"})
        self.assertIn("無效", page)
        self.assertIn('value="101"', page)  # 保留輸入內容
        self.assertIn("已暫存", teacher.post(path, {**scores, "action": "save"}))
        self.assertNotIn(">91<", student.text("/student/grades"))
        self.assertIn("已送出", teacher.post(path, {**scores, "action": "submit"}))
        self.assertIn(">91<", student.text("/student/grades").replace(" ", "").replace("\n", ""))
        self.assertIn("成績已送出", teacher.post(path, {**scores, "action": "save"}))

        Browser(self.app, "admin").post(f"/admin/sections/{section}/reopen-grades")
        self.assertIn("已暫存", teacher.post(path, {**scores, "action": "save"}))

    def test_teacher_only_sees_own_sections(self):
        other = self.section("CS302", "current")
        teacher = Browser(self.app, "t001")
        self.assertEqual(teacher.get(f"/teacher/sections/{other}").status_code, 404)
        self.assertEqual(teacher.get(f"/teacher/sections/{other}/roster.csv").status_code, 404)

    def test_csv_blocks_formula(self):
        self.change("UPDATE users SET name = '=1+1' WHERE account = ?", self.student)
        data = Browser(self.app, "t001").text(f"/teacher/sections/{self.section('CS301', 'current')}/roster.csv")
        self.assertIn("'=1+1", data)

    def test_progress_counts_passed_course_once(self):
        page = Browser(self.app, self.student).text("/student/progress")
        self.assertIn("已取得 46 學分，距離畢業還差 82 學分", page)
        self.assertIn("機率與統計", page.split("還沒修過或未及格的系必修")[1])


class LeaveTests(Case):
    def apply(self, browser, start="2099-01-01", end="2099-01-01", reason="測試"):
        return browser.post("/student/leaves", {"kind": "事假", "start": start, "end": end, "reason": reason})

    def test_validation_and_review(self):
        from campus.clock import now

        today = now().date().isoformat()
        student = Browser(self.app, self.student)
        self.assertIn("超過半年", self.apply(student))
        self.assertIn("不能早於", self.apply(student, today, "2000-01-01"))
        self.assertIn("假單已送出", self.apply(student, today, today))
        self.assertIn("重疊", self.apply(student, today, today))
        leave = self.value("SELECT MAX(id) FROM leaves")

        stranger = Browser(self.app, "t002")
        self.assertIn("不是由你審核", stranger.post(f"/teacher/leaves/{leave}", {"action": "approve"}))
        advisor = Browser(self.app, "t001")
        self.assertIn("請填寫原因", advisor.post(f"/teacher/leaves/{leave}", {"action": "reject"}))
        self.assertIn("已核准假單", advisor.post(f"/teacher/leaves/{leave}", {"action": "approve"}))
        self.assertIn("只有待審核", student.post(f"/student/leaves/{leave}/withdraw"))

    def test_cannot_withdraw_others(self):
        leave = self.value("SELECT id FROM leaves WHERE student_id != ? AND status = '待審核'", self.user(self.student))
        self.assertIn("只有待審核", Browser(self.app, self.student).post(f"/student/leaves/{leave}/withdraw"))


class AdminTests(Case):
    def setUp(self):
        super().setUp()
        self.browser = Browser(self.app, "admin")

    def open_section(self, **changes):
        data = {
            "course": self.value("SELECT id FROM courses WHERE code = 'CS101'"),
            "semester": self.value("SELECT MAX(id) FROM semesters"),
            "teacher": self.user("t003"), "times": "五ABC", "room": "新教室", "capacity": "30",
        }  # fmt: skip
        return self.browser.post("/admin/sections/new", {**data, **changes})

    def test_section_conflicts(self):
        self.assertIn("開課資料已儲存", self.open_section())
        self.assertIn("翁柏宇老師在五ABC已有", self.open_section(room="別間"))
        self.assertIn("已被「計算機概論」使用", self.open_section(teacher=self.user("t002")))
        self.assertIn("格式不正確", self.open_section(times="星期一"))

    def test_section_with_students_is_protected(self):
        section = self.section("CS303")
        page = self.browser.text(f"/admin/sections/{section}/edit")
        data = {n: re.search(rf'name="{n}".*?value="(\d+)" selected', page, re.S)[1] for n in ("course", "semester", "teacher")}
        base = {**data, "room": "理工 201", "capacity": "50", "times": "一234"}
        self.assertIn("已有學生選課", self.browser.post(f"/admin/sections/{section}/edit", {**base, "times": "五ABC"}))
        self.assertIn("目前已有 7 人", self.browser.post(f"/admin/sections/{section}/edit", {**base, "capacity": "3"}))
        self.assertIn("已儲存", self.browser.post(f"/admin/sections/{section}/edit", base))

    def test_cancelled_section_disappears(self):
        self.browser.post(f"/admin/sections/{self.section('CS303')}/cancel")
        self.assertIn("已選 3 學分", Browser(self.app, self.student).text("/student/enroll"))

    def test_new_user_can_log_in(self):
        data = {"role": "student", "account": "S999", "name": "<b>新生</b>", "department": "1", "admission_year": "115",
                "advisor": self.user("t001")}  # fmt: skip
        page = self.browser.post("/admin/users/new", data)
        password = re.search(r"初始密碼是 (\w+)", page)[1]
        self.assertNotIn("<b>新生</b>", self.browser.text("/admin/users"))  # 已跳脫 HTML
        self.assertIn("請先換成自己的密碼", Browser(self.app).login("s999", password))
        self.assertIn("已經存在", self.browser.post("/admin/users/new", data))

    def test_import(self):
        semester = self.value("SELECT MAX(id) FROM semesters")
        sample = (Path(__file__).parent.parent / "campus/static/sample.csv").read_bytes()

        def upload(data):
            return self.browser.post(
                "/admin/import", {"semester": semester, "file": (io.BytesIO(data), "a.csv")},
                content_type="multipart/form-data",
            )  # fmt: skip

        self.assertIn("已匯入 3 門開課", upload(sample))
        self.assertIn("略過 3 筆", upload(sample))
        self.assertIn("略過 3 筆", upload(sample.decode("utf-8-sig").encode("cp950")))
        self.assertIn("資料科學導論", Browser(self.app, self.student).text("/student/planner"))
        page = self.browser.text(f"/admin/sections/{self.section('DS201')}/edit")
        self.assertIn("selected>周以恩", page)
        before = self.value("SELECT COUNT(*) FROM courses")
        broken = sample.decode("utf-8-sig") + "NEW1,新課,3,選修,新系,某人,壞掉,A1,30\n"
        broken = broken.replace("DS201", "DS999")
        self.assertIn("第 5 列", upload(broken.encode()))
        self.assertEqual(self.value("SELECT COUNT(*) FROM courses"), before)
        self.assertIn("缺少欄位", upload(b"a,b\n1,2\n"))

    def test_every_page_renders(self):
        pages = {
            "admin": ["/", "/announcements", "/announcements/1", "/announcements/new", "/admin/announcements/new",
                      "/admin/announcements/1/edit", "/admin/users/new", "/admin/sections", "/admin/courses/new",
                      "/admin/semesters", "/admin/import", "/admin/log", "/password", "/courses/1"],
            "t001": ["/", "/teacher/sections", "/teacher/leaves", "/profile"],
            self.student: ["/", "/student/timetable", "/student/timetable?semester=1", "/student/leaves", "/profile"],
        }  # fmt: skip
        pages["admin"].remove("/announcements/new")
        for account, paths in pages.items():
            browser = Browser(self.app, account)
            for path in paths:
                with self.subTest(account=account, path=path):
                    self.assertEqual(browser.get(path).status_code, 200)
        self.assertEqual(self.browser.get("/courses/9999").status_code, 404)

    def test_semester_flow(self):
        self.browser.post("/admin/semesters/new")
        newest = self.value("SELECT MAX(id) FROM semesters")
        data = {"id": newest, "starts_on": "2030-09-02", "ends_on": "2030-12-31", "enroll_open": "2030-06-01T09:00",
                "enroll_close": "2030-06-20T17:00", "min_credits": "16", "max_credits": "25"}  # fmt: skip
        self.assertIn("學期設定已儲存", self.browser.post("/admin/semesters", data))
        self.assertIn("要晚於開始時間", self.browser.post("/admin/semesters", {**data, "enroll_close": "2030-05-01T09:00"}))
        self.browser.post(f"/admin/semesters/{newest}/current")
        self.assertEqual(self.value("SELECT COUNT(*) FROM semesters WHERE is_current = 1"), 1)
        self.assertEqual(Browser(self.app, self.student).get("/").status_code, 200)


class ScheduleTests(Case):
    def test_parse_and_format(self):
        self.assertEqual(parse_times("一234, 三5"), {(1, 2), (1, 3), (1, 4), (3, 5)})
        self.assertEqual(format_times(parse_times("三a1")), "三1A")
        for bad in ("", "一", "八1", "一0", "1一"):
            with self.subTest(bad=bad), self.assertRaises(RuleError):
                parse_times(bad)

    def test_grid_covers_every_slot_once(self):
        sections = [{"id": 1, "times": parse_times("一3456")}, {"id": 2, "times": parse_times("二1六2")}]
        grid = build_grid(sections)
        area = sum(cell.get("span", 1) for row in grid["rows"] for cell in row["cells"])
        self.assertEqual(area, len(grid["days"]) * len(grid["rows"]))

    def test_calendar(self):
        browser = Browser(self.app, self.student)
        current = self.value("SELECT id FROM semesters WHERE is_current = 1")
        data = browser.get(f"/student/timetable/{current}.ics").get_data().decode()
        self.assertEqual(data.count("BEGIN:VEVENT"), 7)
        self.assertIn("SUMMARY:作業系統", data)
        self.assertRegex(data, r"DTSTART:\d{8}T011000Z\r\nDTEND:\d{8}T040000Z\r\nRRULE:FREQ=WEEKLY;BYDAY=MO")
        self.assertTrue(all(len(line.encode()) <= 75 for line in data.split("\r\n")))


if __name__ == "__main__":
    unittest.main()
