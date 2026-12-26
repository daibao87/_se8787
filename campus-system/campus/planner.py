"""排課助手：從想修的課裡，找出不衝堂、不超過學分上限的組合。

每門課可能有好幾個班，也可以不選，所以是組合搜尋問題。做法是深度優先搜尋加剪枝：
剩下的課全選也比不上目前最好的結果時，就不再往下找。
"""

from .courses import find_sections
from .enrollment import StudentState, blocker
from .rules import RuleError
from .schedule import build_grid

MAX_COURSES = 10
MAX_PLANS = 5
MAX_STEPS = 100_000  # 防止極端輸入占用太久；一般情況遠低於這個數字


def _open_sections(semester):
    return find_sections("s.semester_id = ? AND s.cancelled = 0", semester["id"])


def choices(student_id, semester):
    """可以勾選的課程（同一門課的各班合併成一項），排除已選與已及格的。"""
    state = StudentState(student_id, semester)
    taken = {section["course_id"] for section in state.chosen} | state.passed
    result = {}
    for section in _open_sections(semester):
        if section["course_id"] in taken:
            continue
        item = result.setdefault(
            section["course_id"],
            {**{k: section[k] for k in ("course_id", "code", "name", "credits", "category", "department")}, "sections": []},
        )
        item["sections"].append(section)
    return list(result.values())


def _comfort(sections):
    """排名依據：到校天數越少越好，其次是中間的空堂越少越好。"""
    days = {}
    for section in sections:
        for weekday, period in section["times"]:
            days.setdefault(weekday, []).append(period)
    gaps = sum(max(periods) - min(periods) + 1 - len(periods) for periods in days.values())
    return len(days), gaps


def plan(student_id, semester, course_ids, *, avoid_early=False, free_day=None):
    course_ids = list(dict.fromkeys(course_ids))
    if len(course_ids) > MAX_COURSES:
        raise RuleError(f"一次最多排 {MAX_COURSES} 門課，請取消一些勾選。")
    state = StudentState(student_id, semester)

    options, rejected = [], []
    grouped = {}
    for section in _open_sections(semester):
        grouped.setdefault(section["course_id"], []).append(section)
    for course_id in course_ids:
        usable, reasons = [], []
        for section in grouped.get(course_id, []):
            reason = blocker(section, state)
            if reason is None and avoid_early and any(period == 1 for _, period in section["times"]):
                reason = "有第 1 節的課"
            if reason is None and free_day and any(day == free_day for day, _ in section["times"]):
                reason = "在你想空下來的那一天"
            if reason is None:
                usable.append(section)
            else:
                reasons.append(reason)
        if usable:
            options.append(usable)
        elif course_id in grouped:
            rejected.append({"name": grouped[course_id][0]["name"], "reason": "；".join(dict.fromkeys(reasons))})
    options.sort(key=len)  # 選擇少的先決定，可以更早排除不可能的分支

    found, best, steps = [], 1, 0

    def search(index, picked, busy, credits):
        nonlocal found, best, steps
        steps += 1
        if len(picked) + len(options) - index < best or steps > MAX_STEPS:
            return
        if index == len(options):
            if len(picked) > best:
                best, found = len(picked), []
            found.append(list(picked))
            return
        for section in options[index]:
            if section["times"] & busy or credits + section["credits"] > semester["max_credits"]:
                continue
            search(index + 1, [*picked, section], busy | section["times"], credits + section["credits"])
        search(index + 1, picked, busy, credits)

    search(0, [], set(), state.credits)

    def rank(picked):
        return -sum(section["credits"] for section in picked), *_comfort(state.chosen + picked)

    plans = []
    for picked in sorted(found, key=rank)[:MAX_PLANS]:
        names = {section["course_id"] for section in picked}
        days, gaps = _comfort(state.chosen + picked)
        plans.append(
            {
                "sections": picked,
                "credits": state.credits + sum(section["credits"] for section in picked),
                "days": days,
                "gaps": gaps,
                "left_out": [group[0]["name"] for group in options if group[0]["course_id"] not in names],
                "grid": build_grid(state.chosen + picked),
            }
        )
    return {"plans": plans, "rejected": rejected, "total": len(found)}
