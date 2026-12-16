"""Bài học của khóa: tạo, sửa, xóa, sắp xếp; mục tiêu bài; Learning Item trong bài (vị trí, mục đích, mục tiêu phục vụ)."""
from sqlalchemy import delete, func, select, update

from app.modules.courses.content import quiz_content
from app.modules.courses.items import DECK, EXERCISE, QUIZ, SCENARIO, TEXT, VIDEO, check_placement, default_role, role_after_move
from app.shared import tables as t
from app.shared.audit import audit
from app.shared.auth import AuthUser
from app.shared.db import db, many, one, scalar
from app.shared.errors import bad_request, must
from app.shared.ids import uid

ASSESSMENT_TITLE = "Đánh giá cuối khóa"
_l, _a = t.lessons.c, t.artifacts.c


def get_lesson(org_id: str, lesson_id: str) -> dict:
    return must(one(select(t.lessons).where(_l.id == lesson_id, _l.orgId == org_id)), "Bài học")


def objectives_of(items: list[dict]) -> list[dict]:
    """Mục tiêu bài dạng {id, text}; mục tiêu mới được cấp id, mục tiêu cũ giữ id để item vẫn tham chiếu đúng"""
    return [{"id": x.get("id") or uid("o"), "text": x["text"].strip(), **({"bloom": x["bloom"]} if x.get("bloom") else {}),
             **({"unitIds": x["unitIds"]} if x.get("unitIds") else {})} for x in items if x["text"].strip()]


def create_lesson(k: dict, title: str, summary: str = "", kind: str = "lesson", objectives: list[dict] | None = None,
                  unit_ids: list[str] | None = None) -> dict:
    last = scalar(select(func.max(_l.ord)).where(_l.kitId == k["id"]))
    return one(t.lessons.insert().values(orgId=k["orgId"], kitId=k["id"], ord=(last or 0) + 1, kind=kind, title=title, summary=summary,
                                         objectives=objectives_of(objectives or []), unitIds=unit_ids or []).returning(t.lessons))  # type: ignore[return-value]


def assessment_lesson(k: dict) -> dict:
    """Bài Đánh giá cuối khóa (mỗi khóa một bài, luôn hiện sau cùng); chưa có thì tạo"""
    found = one(select(t.lessons).where(_l.kitId == k["id"], _l.kind == "assessment").limit(1))
    return found or create_lesson(k, ASSESSMENT_TITLE, kind="assessment")


def exam_placement(org_id: str, k: dict, lesson_id: str | None, role: str | None) -> tuple[dict, str | None]:
    """Bài chứa Quiz mới (trống: bài Đánh giá cuối khóa) và role của Quiz (trống: theo loại bài)"""
    lesson = get_lesson(org_id, lesson_id) if lesson_id else assessment_lesson(k)
    if lesson["kitId"] != k["id"]:
        raise bad_request("Bài học không thuộc khóa này")
    return lesson, role or default_role(QUIZ, lesson["kind"])


def patch_lesson(lesson: dict, values: dict) -> dict:
    if "objectives" in values:
        values = {**values, "objectives": objectives_of(values["objectives"])}
        kept = {o["id"] for o in values["objectives"]}
        # item không còn tham chiếu mục tiêu đã xóa
        for a in many(select(_a.id, _a.objectiveIds).where(_a.lessonId == lesson["id"])):
            if not set(a["objectiveIds"]) <= kept:
                db().execute(update(t.artifacts).where(_a.id == a["id"]).values(objectiveIds=[x for x in a["objectiveIds"] if x in kept]))
    return one(update(t.lessons).where(_l.id == lesson["id"]).values(**values, updatedAt=t.func_now()).returning(t.lessons))  # type: ignore[return-value]


def delete_lesson(u: AuthUser, lesson: dict) -> None:
    db().execute(delete(t.lessons).where(_l.id == lesson["id"]))
    audit(u, "lesson.delete", lesson["id"], {"title": lesson["title"]})


def _check_ids(ids: list[str], allowed: set[str], what: str) -> None:
    if len(set(ids)) != len(ids) or not set(ids) <= allowed:
        raise bad_request(f"Danh sách {what} không thuộc khóa này hoặc bị trùng")


def reorder_lessons(k: dict, ids: list[str]) -> None:
    """Thứ tự mới cho các bài được nêu; bài không nêu giữ thứ tự cũ và xếp sau"""
    current = [r["id"] for r in many(select(_l.id).where(_l.kitId == k["id"]).order_by(_l.ord, _l.createdAt))]
    _check_ids(ids, set(current), "bài học")
    for i, lid in enumerate([*ids, *[x for x in current if x not in ids]]):
        db().execute(update(t.lessons).where(_l.id == lid).values(ord=i + 1))


def reorder_items(lesson: dict, ids: list[str]) -> None:
    """Đặt các item vào bài theo thứ tự cho trước; item từ bài khác của cùng khóa được chuyển sang.
    Item chuyển bài: đổi role nếu cần (Quiz vào / ra bài Đánh giá cuối khóa) và bỏ tham chiếu mục tiêu của bài cũ"""
    in_kit = {r["id"]: r for r in many(select(_a.id, _a.type, _a.role, _a.lessonId).where(_a.kitId == lesson["kitId"], _a.lessonId.is_not(None)))}
    _check_ids(ids, set(in_kit), "item")
    for aid in ids:
        a = in_kit[aid]
        if a["lessonId"] == lesson["id"]:
            continue
        role = role_after_move(a["type"], a["role"], lesson["kind"])
        check_placement(a["type"], role, lesson["kind"])
        db().execute(update(t.artifacts).where(_a.id == aid).values(role=role, objectiveIds=[]))
    rest = [r["id"] for r in many(select(_a.id).where(_a.lessonId == lesson["id"], _a.id.not_in(ids)).order_by(_a.ord))] if ids else []
    for i, aid in enumerate([*ids, *rest]):
        db().execute(update(t.artifacts).where(_a.id == aid).values(lessonId=lesson["id"], ord=i + 1))


def check_item_meta(a: dict, values: dict) -> dict:
    """role hợp với loại item và bài; mục tiêu phục vụ phải là mục tiêu của bài chứa item"""
    lesson = one(select(t.lessons).where(_l.id == a["lessonId"])) if a["lessonId"] else None
    if "role" in values:
        if not lesson:
            raise bad_request("Đề trong Kho đề không thuộc bài nào nên không đặt mục đích")
        check_placement(a["type"], values["role"], lesson["kind"])
    if "objectiveIds" in values:
        known = {o["id"] for o in (lesson or {}).get("objectives") or []}
        ids = list(dict.fromkeys(values["objectiveIds"]))
        if not set(ids) <= known:
            raise bad_request("Mục tiêu không thuộc bài chứa item này", "bad_objective")
        values = {**values, "objectiveIds": ids}
    return values


def blank_content(item_type: str, title: str, kit: dict) -> dict:
    """Nội dung trống đúng schema của loại item (người soạn tự viết)"""
    if item_type == TEXT:
        return {"blocks": [{"id": uid("b"), "t": "heading", "h": title, "p": ""}]}
    if item_type in (DECK, VIDEO):
        return {"slides": [{"id": uid("s"), "layout": "cover", "title": title, "notes": ""}], **({"chapters": []} if item_type == VIDEO else {})}
    if item_type == SCENARIO:
        return {"character": {"name": "", "role": ""}, "learner": "", "intro": "", "scenes": []}
    if item_type == EXERCISE:
        return {"steps": []}
    if item_type == QUIZ:
        return quiz_content(kit, [])
    raise bad_request("Loại item không hỗ trợ")
