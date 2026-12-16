"""Khóa học và tài liệu: đọc, tạo, dạng dữ liệu trả cho web."""
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update

from app.adapters.ai import embed
from app.modules.courses.drafts import KitBrief
from app.modules.courses.duration import estimate_minutes
from app.modules.courses.items import check_placement, default_role
from app.modules.courses.planning import DEFAULT_TARGET_MINUTES
from app.modules.sources.service import Hit, hybrid_search
from app.shared import tables as t
from app.shared.db import db, many, one, scalar
from app.shared.errors import must

VN = ZoneInfo("Asia/Ho_Chi_Minh")
IMG_OF = {"text": "office", "deck": "desk", "scenario": "person", "video": "video", "guide": "screen", "exam": "desk"}
_k, _a, _s, _l = t.kits.c, t.artifacts.c, t.sources.c, t.lessons.c


def opt(d: dict, key: str, default: object) -> object:
    """Giống `d[key] ?? default` của JS"""
    v = d.get(key)
    return default if v is None else v


def fmt(d: datetime) -> str:
    """Giống toLocaleString('vi-VN') của bản Node: "10:05 27/11/2026" """
    return d.astimezone(VN).strftime("%H:%M %d/%m/%Y")


def get_kit(org_id: str, kit_id: str) -> dict:
    return must(one(select(t.kits).where(_k.id == kit_id, _k.orgId == org_id)), "Khóa học")


def is_bank(k: dict) -> bool:
    """Khóa ẩn chứa một đề trong Kho đề tạo thẳng từ tài liệu nguồn (không phải khóa học)"""
    return bool((k.get("details") or {}).get("bank"))


def theme_of(k: dict) -> dict | None:
    """Giao diện khóa (màu nhấn, font) lưu trong details"""
    return (k.get("details") or {}).get("theme")


# khóa metadata của item trong DTO; trình soạn tách phần còn lại làm nội dung
ITEM_META = ("id", "kitId", "lessonId", "ord", "type", "title", "summary", "status", "img", "publishedVersion", "role", "required", "objectiveIds",
             "knowledgeRefs", "durationMinutes", "estimatedMinutes", "minutes", "updated", "updatedAt")


def artifact_meta(a: dict) -> dict:
    """Metadata Learning Item (không gồm nội dung). summary là mục đích của item, role là mục đích sư phạm, vị trí là lessonId + ord.
    minutes: thời lượng người soạn đặt, không có thì ước lượng từ nội dung"""
    estimated = estimate_minutes(a["type"], a["content"])
    return {"id": a["id"], "kitId": a["kitId"], "lessonId": a["lessonId"], "ord": a["ord"], "type": a["type"], "title": a["title"], "summary": a["summary"],
            "status": a["status"], "img": a["img"], "publishedVersion": a["publishedVersion"], "role": a["role"], "required": a["required"],
            "objectiveIds": a["objectiveIds"], "knowledgeRefs": a["knowledgeRefs"], "durationMinutes": a["durationMinutes"],
            "estimatedMinutes": estimated, "minutes": a["durationMinutes"] or estimated, "updated": fmt(a["updatedAt"]), "updatedAt": a["updatedAt"]}


def artifact_dto(a: dict) -> dict:
    """Tài liệu đầy đủ cho màn soạn: nội dung trải phẳng"""
    return {**(a["content"] or {}), **artifact_meta(a)}


def kit_artifacts(kit_id: str) -> list[dict]:
    """Mọi item của khóa theo thứ tự học: bài (bài kiểm tra cuối khóa sau cùng), rồi thứ tự trong bài"""
    j = t.artifacts.outerjoin(t.lessons, _l.id == _a.lessonId)
    return many(select(t.artifacts).select_from(j).where(_a.kitId == kit_id).order_by(_l.kind == "assessment", _l.ord, _a.ord, _a.createdAt))


def kit_lessons(kit_id: str, arts: list[dict] | None = None) -> list[dict]:
    """Cây Lesson → Item của khóa, kèm thời lượng ước lượng"""
    arts = kit_artifacts(kit_id) if arts is None else arts
    rows = many(select(t.lessons).where(_l.kitId == kit_id).order_by(_l.kind == "assessment", _l.ord, _l.createdAt))
    out = []
    for x in rows:
        items = [artifact_meta(a) for a in arts if a["lessonId"] == x["id"]]
        out.append({"id": x["id"], "kind": x["kind"], "ord": x["ord"], "title": x["title"], "summary": x["summary"], "objectives": x["objectives"],
                    "unitIds": x["unitIds"], "minutes": sum(i["minutes"] for i in items), "items": items})
    return out


def kit_dto(k: dict) -> dict:
    d = k["details"] or {}
    arts = kit_artifacts(k["id"])
    srcs = many(select(_s.id, _s.name, _s.version, _s.status, _s.sensitive).where(_s.id.in_(k["sourceIds"]))) if k["sourceIds"] else []
    lessons = kit_lessons(k["id"], arts)
    return {
        "id": k["id"], "title": k["title"], "desc": k["goal"], "goalText": opt(d, "goalText", ""), "audience": opt(d, "audience", ""), "goals": opt(d, "goals", []),
        "takeaways": opt(d, "takeaways", []), "metrics": opt(d, "metrics", []), "practice": opt(d, "practice", "balanced"),
        "outline": opt(d, "outline", {"sections": []}), "warnings": opt(d, "warnings", []), "targetMinutes": int(d.get("targetMinutes") or DEFAULT_TARGET_MINUTES),
        "skill": k["skillId"], "level": k["level"], "stage": k["stage"], "img": k["img"], "updated": fmt(k["updatedAt"]), "updatedAt": k["updatedAt"],
        "sources": srcs, "sourceIds": k["sourceIds"], "artifacts": [artifact_meta(a) for a in arts], "job": d.get("job"), "theme": d.get("theme"), "bank": is_bank(k),
        "lessons": lessons, "minutes": sum(x["minutes"] for x in lessons),
    }


def review_summaries(org_id: str) -> dict[str, dict]:
    """Tình trạng review của khóa: số người được mời theo từng trạng thái, số góp ý chưa xử lý"""
    r, c = t.kit_reviews.c, t.review_comments.c
    out: dict[str, dict] = {}

    def of(kid: str) -> dict:
        return out.setdefault(kid, {"total": 0, "pending": 0, "approved": 0, "changes": 0, "open": 0})

    for row in many(select(r.kitId, r.status).where(r.orgId == org_id)):
        x = of(row["kitId"])
        x["total"] += 1
        x[row["status"]] += 1
    for row in many(select(c.kitId).where(c.orgId == org_id, c.resolvedAt.is_(None), c.parentId.is_(None))):
        of(row["kitId"])["open"] += 1
    return out


def list_kits(org_id: str) -> list[dict]:
    kits = many(select(t.kits, t.users.c.name.label("by")).select_from(t.kits.outerjoin(t.users, t.users.c.id == _k.createdBy))
                .where(_k.orgId == org_id).order_by(_k.updatedAt.desc()))
    arts = many(select(t.artifacts).where(_a.orgId == org_id).order_by(_a.createdAt))
    reviews = review_summaries(org_id)
    return [{
        "id": k["id"], "title": k["title"], "desc": k["goal"], "skill": k["skillId"], "level": k["level"], "stage": k["stage"], "img": k["img"], "createdBy": k["by"] or "",
        "updated": fmt(k["updatedAt"]), "updatedAt": k["updatedAt"], "artifacts": [artifact_meta(a) for a in arts if a["kitId"] == k["id"]], "review": reviews.get(k["id"]),
    } for k in kits if not is_bank(k)]


def _skill_name(org_id: str, skill_id: str | None) -> str:
    if not skill_id:
        return "chưa chọn"
    s = one(select(t.skills.c.name).where(t.skills.c.id == skill_id, t.skills.c.orgId == org_id))
    return s["name"] if s else skill_id


def brief_of(k: dict) -> KitBrief:
    d = k["details"] or {}
    return KitBrief(title=k["title"], goal=k["goal"], audience=opt(d, "audience", ""), goals=opt(d, "goals", []), takeaways=opt(d, "takeaways", []), metrics=opt(d, "metrics", []),
                    skillName=_skill_name(k["orgId"], k["skillId"]), level=k["level"] or 1, practice=opt(d, "practice", "balanced"),
                    targetMinutes=int(d.get("targetMinutes") or DEFAULT_TARGET_MINUTES), notes=tuple(d.get("notes") or ()))


def patch_kit(kit_id: str, values: dict | None = None, details: dict | None = None) -> None:
    """Cập nhật cột của khóa và gộp thêm vào details (đọc lại details mới nhất để không ghi đè thay đổi khác)"""
    changes = dict(values or {})
    if details:
        cur = one(select(_k.details).where(_k.id == kit_id))
        changes["details"] = {**((cur or {}).get("details") or {}), **details}
    db().execute(update(t.kits).where(_k.id == kit_id).values(**changes, updatedAt=t.func_now()))


def gather(org_id: str, source_ids: list[str], queries: list[str], per_query: int = 4, max_hits: int = 14) -> list[Hit]:
    """Gộp kết quả tìm kiếm nhiều câu hỏi, bỏ trùng, xen kẽ để mỗi mục dàn ý đều có đoạn nguồn"""
    if not source_ids or not queries:
        return []
    lists = [hybrid_search(org_id, source_ids, q, v, per_query) for q, v in zip(queries, embed(org_id, queries), strict=True)]
    seen: dict[str, Hit] = {}
    for i in range(per_query):
        for lst in lists:
            if i < len(lst) and lst[i].id not in seen:
                seen[lst[i].id] = lst[i]
    return list(seen.values())[:max_hits]


def create_artifact(k: dict, plan: dict, status: str = "generating", content: dict | None = None, lesson_id: str | None = None,
                    role: str | None = None, required: bool = True) -> dict:
    """Item mới nằm cuối bài (lesson_id); trống: đề trong Kho đề tạo thẳng từ tài liệu. role trống: mặc định theo loại và bài"""
    lesson = one(select(_l.kind).where(_l.id == lesson_id)) if lesson_id else None
    kind = lesson["kind"] if lesson else None
    role = role or default_role(plan["type"], kind)
    if kind:
        check_placement(plan["type"], role, kind)
    last = scalar(select(func.max(_a.ord)).where(_a.lessonId == lesson_id)) if lesson_id else None
    a = one(t.artifacts.insert().values(
        orgId=k["orgId"], kitId=k["id"], lessonId=lesson_id, ord=(last or 0) + 1 if lesson_id else 0, type=plan["type"], title=plan.get("title") or "Item mới",
        summary=plan.get("summary") or "", status=status, img=IMG_OF.get(plan["type"], "office"), content={**(content or {}), "plan": plan},
        role=role, required=required,
    ).returning(t.artifacts))
    return set_artifact(a["id"], content=a["content"]) if plan["type"] == "exam" and (content or {}).get("quiz") else a


def get_artifact(org_id: str, artifact_id: str) -> dict:
    return must(one(select(t.artifacts).where(_a.id == artifact_id, _a.orgId == org_id)), "Tài liệu")


def set_artifact(artifact_id: str, **values: object) -> dict:
    """Ghi item; nội dung Quiz đổi thì đồng bộ câu hỏi vào Question Bank (gán bankId cho câu mới)"""
    a = one(update(t.artifacts).where(_a.id == artifact_id).values(**values, updatedAt=t.func_now()).returning(t.artifacts))
    if a and a["type"] == "exam" and "content" in values:
        from app.modules.exams.bank import sync_exam  # exams phụ thuộc courses: nhập muộn
        qs = sync_exam(a)
        if qs is not None:
            content = {**a["content"], "quiz": {**a["content"]["quiz"], "questions": qs}}
            a = one(update(t.artifacts).where(_a.id == artifact_id).values(content=content).returning(t.artifacts))
    return a
