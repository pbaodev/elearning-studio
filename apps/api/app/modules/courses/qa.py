"""Báo cáo QA của khóa theo bài và theo item: mục tiêu chưa được phủ (không item nào dạy / không Quiz nào kiểm tra),
item không trích đơn vị kiến thức, khối không có nguồn, trùng tên, thời lượng lệch kế hoạch quá ±20%, tổng thời lượng
lệch mục tiêu. Chỉ dùng quy tắc (validate.py) - kiểm bằng AI để sau."""
from collections import Counter

from app.modules.courses.items import QUIZ
from app.modules.courses.planning import DEFAULT_TARGET_MINUTES, TOLERANCE, within
from app.modules.courses.service import artifact_meta, kit_artifacts, kit_lessons
from app.modules.courses.validate import publish_issues


def _item_issues(a: dict, meta: dict, has_sources: bool) -> list[str]:
    out = []
    if a["status"] in ("generating", "failed"):
        out.append("AI đang soạn" if a["status"] == "generating" else "AI soạn lỗi, cần soạn lại")
    checks = publish_issues(a)
    out += checks["blocking"] + checks["warnings"]
    refs = a["knowledgeRefs"] or []
    if has_sources and a["type"] != QUIZ and a["status"] != "generating":
        if not refs:
            out.append("Chưa trích dẫn đoạn nguồn nào")
        elif not any(r.get("unitIds") for r in refs):
            out.append("Trích dẫn chưa gắn đơn vị kiến thức")
    planned = ((a["content"] or {}).get("plan") or {}).get("minutes")
    est = meta["minutes"]
    if planned and a["status"] not in ("generating", "failed") and abs(est - planned) > planned * TOLERANCE:
        out.append(f"Thời lượng {est} phút lệch kế hoạch {planned} phút quá {round(TOLERANCE * 100)}%")
    return out


def qa_report(k: dict) -> dict:
    arts = kit_artifacts(k["id"])
    by_id = {a["id"]: a for a in arts}
    has_sources = bool(k["sourceIds"])
    lessons, course_issues = [], []
    dup_titles = {t for t, n in Counter(a["title"].strip().lower() for a in arts).items() if n > 1}
    for le in kit_lessons(k["id"], arts):
        items = le["items"]
        teach = [i for i in items if i["type"] != QUIZ]
        quizzes = [i for i in items if i["type"] == QUIZ]
        objectives = []
        for o in le["objectives"]:
            taught = [i["title"] for i in teach if o["id"] in (i["objectiveIds"] or [])]
            checked = [i["title"] for i in quizzes if o["id"] in (i["objectiveIds"] or [])]
            objectives.append({"id": o["id"], "text": o["text"], "bloom": o.get("bloom"), "taughtBy": taught, "checkedBy": checked,
                               "covered": bool(taught), "assessed": bool(checked)})
        issues = []
        if le["kind"] == "lesson" and not le["objectives"]:
            issues.append("Bài chưa có mục tiêu")
        if le["kind"] == "lesson" and not quizzes:
            issues.append("Bài chưa có Quiz cuối bài")
        uncovered = [o["text"] for o in objectives if not o["covered"]]
        if uncovered:
            issues.append(f"{len(uncovered)} mục tiêu chưa có item nào dạy")
        unassessed = [o["text"] for o in objectives if not o["assessed"]]
        if quizzes and unassessed:
            issues.append(f"{len(unassessed)} mục tiêu chưa có Quiz kiểm tra")
        item_rows = []
        for i in items:
            a = by_id[i["id"]]
            its = _item_issues(a, i, has_sources)
            if a["title"].strip().lower() in dup_titles:
                its.append("Trùng tên với item khác trong khóa")
            item_rows.append({"id": i["id"], "type": i["type"], "title": i["title"], "minutes": i["minutes"], "issues": its})
        lessons.append({"id": le["id"], "title": le["title"], "kind": le["kind"], "minutes": le["minutes"], "objectives": objectives,
                        "issues": issues, "items": item_rows})
    target = int((k["details"] or {}).get("targetMinutes") or DEFAULT_TARGET_MINUTES)
    total = sum(artifact_meta(a)["minutes"] for a in arts)
    if arts and not within(total, target):
        course_issues.append(f"Tổng thời lượng {total} phút lệch quá {round(TOLERANCE * 100)}% so với mục tiêu {target} phút")
    uncovered = [{"lesson": le["title"], "objective": o["text"]} for le in lessons for o in le["objectives"] if not o["covered"]]
    count = len(course_issues) + sum(len(le["issues"]) + sum(len(i["issues"]) for i in le["items"]) for le in lessons)
    return {"targetMinutes": target, "totalMinutes": total, "issues": course_issues, "uncoveredObjectives": uncovered, "lessons": lessons, "count": count}
