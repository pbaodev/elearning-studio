"""Bài học của khóa: tạo, sửa, xóa, sắp xếp; item trong bài; bài kiểm tra cuối khóa; phiên bản cả khóa."""
from sqlalchemy import delete, func, select, update

from app.modules.courses.publish import publish_ready
from app.shared import tables as t
from app.shared.audit import audit
from app.shared.auth import AuthUser
from app.shared.db import db, many, one, scalar
from app.shared.errors import bad_request, must
from app.shared.ids import uid

ASSESSMENT_TITLE = "Đánh giá cuối khóa"
_l, _a, _r = t.lessons.c, t.artifacts.c, t.course_releases.c


def get_lesson(org_id: str, lesson_id: str) -> dict:
    return must(one(select(t.lessons).where(_l.id == lesson_id, _l.orgId == org_id)), "Bài học")


def create_lesson(k: dict, title: str, summary: str = "", kind: str = "lesson", objectives: list[str] | None = None) -> dict:
    last = scalar(select(func.max(_l.ord)).where(_l.kitId == k["id"]))
    return one(t.lessons.insert().values(orgId=k["orgId"], kitId=k["id"], ord=(last or 0) + 1, kind=kind, title=title, summary=summary,
                                         objectives=objectives or []).returning(t.lessons))  # type: ignore[return-value]


def assessment_lesson(k: dict) -> dict:
    """Bài kiểm tra cuối khóa (mỗi khóa một bài, luôn hiện sau cùng); chưa có thì tạo"""
    found = one(select(t.lessons).where(_l.kitId == k["id"], _l.kind == "assessment").limit(1))
    return found or create_lesson(k, ASSESSMENT_TITLE, kind="assessment")


def patch_lesson(lesson: dict, values: dict) -> dict:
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
    """Đặt các item vào bài theo thứ tự cho trước; item từ bài khác của cùng khóa được chuyển sang"""
    in_kit = {r["id"] for r in many(select(_a.id).where(_a.kitId == lesson["kitId"], _a.lessonId.is_not(None)))}
    _check_ids(ids, in_kit, "item")
    rest = [r["id"] for r in many(select(_a.id).where(_a.lessonId == lesson["id"], _a.id.not_in(ids)).order_by(_a.ord))] if ids else []
    for i, aid in enumerate([*ids, *rest]):
        db().execute(update(t.artifacts).where(_a.id == aid).values(lessonId=lesson["id"], ord=i + 1))


def blank_content(item_type: str, title: str) -> dict:
    """Nội dung trống của item người soạn tự viết (không nhờ AI)"""
    if item_type == "qr":
        return {"lessons": [{"id": uid("l"), "kind": "lesson", "title": title, "blocks": []}]}
    if item_type in ("deck", "video"):
        return {"slides": [{"id": uid("s"), "layout": "cover", "title": title, "notes": ""}], **({"chapters": []} if item_type == "video" else {})}
    if item_type == "scenario":
        return {"character": {"name": "", "role": ""}, "learner": "", "intro": "", "scenes": []}
    return {}


# ---------- phiên bản cả khóa ----------
def release_dto(r: dict) -> dict:
    return {"id": r["id"], "version": r["version"], "items": r["items"], "note": r["note"], "createdBy": r["createdBy"], "createdAt": r["createdAt"]}


def list_releases(kit_id: str) -> list[dict]:
    return [release_dto(r) for r in many(select(t.course_releases).where(_r.kitId == kit_id).order_by(_r.version.desc()))]


def create_release(u: AuthUser, k: dict, note: str) -> dict:
    """Xuất bản mọi item sẵn sàng rồi ghim phiên bản của từng item. Không có gì đổi so với lần trước thì trả lại lần trước"""
    result = publish_ready(u, k, note or "Phát hành khóa")
    items = {r["id"]: r["publishedVersion"] for r in many(select(_a.id, _a.publishedVersion).where(
        _a.kitId == k["id"], _a.lessonId.is_not(None), _a.publishedVersion.is_not(None)))}
    latest = one(select(t.course_releases).where(_r.kitId == k["id"]).order_by(_r.version.desc()).limit(1))
    if latest and latest["items"] == items:
        return {"release": release_dto(latest), "created": False, **result}
    if not items:
        raise bad_request("Khóa chưa có item nào xuất bản được", "not_ready")
    row = one(t.course_releases.insert().values(orgId=k["orgId"], kitId=k["id"], version=(latest["version"] if latest else 0) + 1, items=items,
                                                note=note, createdBy=u.id).returning(t.course_releases))
    audit(u, "kit.release", k["id"], {"version": row["version"], "items": len(items)})  # type: ignore[index]
    return {"release": release_dto(row), "created": True, **result}  # type: ignore[arg-type]
