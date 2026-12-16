"""Phát hành khóa (Course Release): ảnh chụp cả cấu trúc khóa tại một thời điểm.

snapshot = {"lessons": [{id, kind, title, items: [{id, type, role, required, title, version}]}]}
Thứ tự bài và thứ tự item là thứ tự trong danh sách; version là phiên bản nội dung đã xuất bản của item.
Item chưa xuất bản không vào snapshot. Gói SCORM dựng từ snapshot nên xuất lại một release luôn ra đúng khóa đã phát hành.
"""
from sqlalchemy import select

from app.modules.courses.publish import publish_ready
from app.modules.courses.service import kit_artifacts
from app.shared import tables as t
from app.shared.audit import audit
from app.shared.auth import AuthUser
from app.shared.db import many, one
from app.shared.errors import bad_request, must

_l, _r = t.lessons.c, t.course_releases.c
ITEM_KEYS = ("title", "role", "required")


def snapshot_of(kit_id: str, versions: dict[str, int] | None = None) -> dict:
    """Cấu trúc khóa hiện tại với phiên bản đã xuất bản của item (versions: phiên bản ghim riêng, ví dụ khi gửi sang LMS)"""
    arts = kit_artifacts(kit_id)
    lessons = many(select(t.lessons).where(_l.kitId == kit_id).order_by(_l.kind == "assessment", _l.ord, _l.createdAt))
    out = []
    for x in lessons:
        items = []
        for a in arts:
            v = (versions or {}).get(a["id"]) if versions is not None else a["publishedVersion"]
            if a["lessonId"] == x["id"] and v:
                items.append({"id": a["id"], "type": a["type"], "role": a["role"], "required": a["required"], "title": a["title"], "version": v})
        out.append({"id": x["id"], "kind": x["kind"], "title": x["title"], "items": items})
    return {"lessons": out}


def snapshot_versions(snapshot: dict) -> dict[str, int]:
    return {i["id"]: i["version"] for x in snapshot["lessons"] for i in x["items"]}


def _order_changed(before: list[str], after: list[str]) -> set[str]:
    """Phần tử có mặt ở cả hai mà vị trí tương đối đã đổi"""
    common = set(before) & set(after)
    b, a = [x for x in before if x in common], [x for x in after if x in common]
    return {x for x, y in zip(b, a, strict=True) if x != y}


def _lesson_changes(prev: list[dict], cur: list[dict]) -> list[dict]:
    p, c = {x["id"]: x for x in prev}, {x["id"]: x for x in cur}
    out = [{"kind": "lesson_added", "lessonId": x["id"], "label": f'Thêm bài "{x["title"]}"'} for x in cur if x["id"] not in p]
    out += [{"kind": "lesson_removed", "lessonId": x["id"], "label": f'Bỏ bài "{x["title"]}"'} for x in prev if x["id"] not in c]
    moved = _order_changed([x["id"] for x in prev], [x["id"] for x in cur])
    out += [{"kind": "lesson_moved", "lessonId": x["id"], "label": f'Đổi thứ tự bài "{x["title"]}"'} for x in cur if x["id"] in moved]
    out += [{"kind": "lesson_renamed", "lessonId": x["id"], "label": f'Đổi tên bài "{p[x["id"]]["title"]}" thành "{x["title"]}"'}
            for x in cur if x["id"] in p and p[x["id"]]["title"] != x["title"]]
    return out


def _item_changes(prev: list[dict], cur: list[dict]) -> list[dict]:
    def where(lessons: list[dict]) -> dict[str, tuple[dict, dict]]:
        return {i["id"]: (i, x) for x in lessons for i in x["items"]}

    p, c = where(prev), where(cur)
    out = [{"kind": "item_added", "itemId": i, "label": f'Thêm "{it["title"]}" vào bài "{x["title"]}"'} for i, (it, x) in c.items() if i not in p]
    out += [{"kind": "item_removed", "itemId": i, "label": f'Bỏ "{it["title"]}" khỏi bài "{x["title"]}"'} for i, (it, x) in p.items() if i not in c]
    for i, (it, x) in c.items():
        if i not in p:
            continue
        old, old_lesson = p[i]
        if old_lesson["id"] != x["id"]:
            out.append({"kind": "item_moved", "itemId": i, "label": f'Chuyển "{it["title"]}" từ bài "{old_lesson["title"]}" sang bài "{x["title"]}"'})
        if old["version"] != it["version"]:
            out.append({"kind": "item_updated", "itemId": i, "label": f'"{it["title"]}": phiên bản {old["version"]} → {it["version"]}'})
        if any(old.get(k) != it.get(k) for k in ITEM_KEYS):
            out.append({"kind": "item_meta", "itemId": i, "label": f'"{it["title"]}": đổi tên, mục đích hoặc bắt buộc'})
    for x in cur:
        before = next((y for y in prev if y["id"] == x["id"]), None)
        if not before:
            continue
        moved = _order_changed([i["id"] for i in before["items"]], [i["id"] for i in x["items"]])
        out += [{"kind": "item_reordered", "itemId": i["id"], "label": f'Đổi thứ tự "{i["title"]}" trong bài "{x["title"]}"'} for i in x["items"] if i["id"] in moved]
    return out


def diff_snapshots(prev: dict | None, cur: dict) -> list[dict]:
    """Thay đổi của khóa so với lần phát hành trước: bài, thứ tự bài, item, thứ tự item, chuyển bài, phiên bản nội dung"""
    before = (prev or {"lessons": []})["lessons"]
    return _lesson_changes(before, cur["lessons"]) + _item_changes(before, cur["lessons"])


def release_dto(r: dict) -> dict:
    items = sum(len(x["items"]) for x in r["snapshot"]["lessons"])
    return {"id": r["id"], "version": r["version"], "snapshot": r["snapshot"], "changes": r["changes"], "items": items,
            "note": r["note"], "createdBy": r["createdBy"], "createdAt": r["createdAt"]}


def list_releases(kit_id: str) -> list[dict]:
    return [release_dto(r) for r in many(select(t.course_releases).where(_r.kitId == kit_id).order_by(_r.version.desc()))]


def get_release(kit_id: str, version: int) -> dict:
    return must(one(select(t.course_releases).where(_r.kitId == kit_id, _r.version == version)), "Phiên bản khóa")


def create_release(u: AuthUser, k: dict, note: str) -> dict:
    """Xuất bản mọi item sẵn sàng rồi chụp cấu trúc khóa. Không có thay đổi nào so với lần trước thì trả lại lần trước"""
    result = publish_ready(u, k, note or "Phát hành khóa")
    snap = snapshot_of(k["id"])
    if not snapshot_versions(snap):
        raise bad_request("Khóa chưa có item nào xuất bản được", "not_ready")
    latest = one(select(t.course_releases).where(_r.kitId == k["id"]).order_by(_r.version.desc()).limit(1))
    changes = diff_snapshots(latest["snapshot"] if latest else None, snap)
    if latest and not changes:
        return {"release": release_dto(latest), "created": False, **result}
    row = one(t.course_releases.insert().values(orgId=k["orgId"], kitId=k["id"], version=(latest["version"] if latest else 0) + 1, snapshot=snap,
                                                changes=changes, note=note, createdBy=u.id).returning(t.course_releases))
    audit(u, "kit.release", k["id"], {"version": row["version"], "changes": len(changes)})  # type: ignore[index]
    return {"release": release_dto(row), "created": True, **result}  # type: ignore[arg-type]
