"""Job nền soạn khóa: chi tiết (kit.draft), dàn ý các bài (kit.outline), soạn một Learning Item (artifact.generate).
Mỗi item soạn từ tài liệu nguồn theo mục đích riêng của nó; AI biết các item khác trong bài để nối tiếp, không lặp lại."""
from sqlalchemy import select

from app.modules.courses import drafts, plan_ai, plan_service
from app.modules.courses.content import deck_content, scenario_content, text_content, video_content
from app.modules.courses.items import DECK, TEXT, TYPE_NAMES
from app.modules.courses.knowledge import knowledge_refs, lesson_knowledge, with_unit_ids
from app.modules.courses.service import brief_of, gather, get_kit, patch_kit, set_artifact
from app.modules.courses.units import unit_hits, units_by_chunk
from app.modules.sources.service import source_digest
from app.shared import tables as t
from app.shared.db import independent, many, one
from app.shared.jobs import MAX_ATTEMPTS, JobCtx, define_job

MAX_LEVEL = 3
MAX_UNIT_HITS = 16


@define_job("kit.draft")
def draft_details(ctx: JobCtx) -> dict:
    k = get_kit(ctx.job["orgId"], str(ctx.payload["kitId"]))
    d = k["details"] or {}
    goal = d.get("goalText") or k["goal"]
    ctx.report(15, "Đọc tài liệu nguồn")
    srcs = many(select(t.sources).where(t.sources.c.id.in_(k["sourceIds"]))) if k["sourceIds"] else []
    hits = gather(k["orgId"], k["sourceIds"], [goal], 10, 10)
    skills = many(select(t.skills.c.id, t.skills.c.name).where(t.skills.c.orgId == k["orgId"]))
    ctx.report(45, "Viết mục tiêu, đối tượng và kế hoạch tài liệu")
    r = drafts.draft_details(k["orgId"], goal, skills, hits, [s["name"] for s in srcs], [s["name"] for s in srcs if s["sensitive"]],
                             source_digest(k["sourceIds"]))
    skill_ok = any(s["id"] == r["skillId"] for s in skills)
    patch_kit(k["id"], {
        "title": r["title"], "goal": r["desc"],
        "skillId": k["skillId"] or (r["skillId"] if skill_ok else None),
        "level": k["level"] or min(MAX_LEVEL, max(1, r["level"])),
    }, {
        "audience": d.get("audienceHint") or r["audience"], "goals": r["goals"], "takeaways": r["takeaways"], "metrics": r["metrics"], "practice": r["practice"],
        "warnings": r["warnings"], "job": None,
        **({"targetMinutes": d["targetMinutes"]} if d.get("targetMinutes") else {}),
    })
    ctx.report(80, "Xem brief còn thiếu gì")
    known = {f for f, key in (("targetMinutes", "targetMinutes"), ("audience", "audienceHint")) if d.get(key)}
    asked = [] if (d.get("clarify") or {}).get("done") else plan_ai.clarify(k["orgId"], goal, d.get("audienceHint") or r["audience"], bool(k["sourceIds"]))
    questions = [q for q in asked if q["field"] not in known]
    patch_kit(k["id"], details={"clarify": {"questions": questions, "answers": {}, "done": not questions}})
    return {"kitId": k["id"]}


@define_job("kit.outline")
def draft_outline(ctx: JobCtx) -> dict:
    """Dàn ý của khóa: các bài học và ý chính của từng bài"""
    k = get_kit(ctx.job["orgId"], str(ctx.payload["kitId"]))
    ctx.report(20, "Lập kế hoạch bài học từ đơn vị kiến thức")
    outline = plan_service.make_plan(k)
    if not outline["sections"]:
        # dàn ý rỗng mà báo xong thì màn dàn ý chỉ hiện lại nút "Lập dàn ý": báo lỗi để thử lại / cho người soạn biết
        raise ValueError("AI chưa lập được dàn ý từ mục tiêu này. Mô tả rõ hơn mục tiêu, đối tượng, hoặc tải tài liệu nguồn rồi thử lại.")
    return {"kitId": k["id"]}


def _context(a: dict, p: dict) -> dict:
    """Item cần soạn: tên, mục đích, ý chính (từ dàn ý), bài chứa nó và các item khác trong bài"""
    lesson = one(select(t.lessons.c.title).where(t.lessons.c.id == a["lessonId"])) if a["lessonId"] else None
    others = many(select(t.artifacts.c.type, t.artifacts.c.title, t.artifacts.c.summary).where(
        t.artifacts.c.lessonId == a["lessonId"], t.artifacts.c.id != a["id"]).order_by(t.artifacts.c.ord)) if a["lessonId"] else []
    return {"title": a["title"], "type": a["type"], "summary": a["summary"], "lesson": lesson["title"] if lesson else None, "points": p.get("points") or [],
            "minutes": p.get("minutes"), "unitIds": p.get("unitIds") or [],
            "siblings": [f"{TYPE_NAMES.get(x['type'], x['type'])} \"{x['title']}\"" + (f": {x['summary']}" if x["summary"] else "") for x in others]}


def _hits(k: dict, a: dict, item: dict) -> list:
    """Căn cứ: các đoạn chứa đơn vị kiến thức kế hoạch gán cho bài (không tìm lại trong cả tài liệu, để các item nhất quán);
    bài chưa có unit thì tìm trong tài liệu nguồn theo mục đích và ý chính; khóa không có nguồn thì dùng kiến thức các item khác"""
    hits = unit_hits(item["unitIds"])
    if hits:
        return hits[:MAX_UNIT_HITS]
    queries = [f"{item['title']}. {item['summary']}", *item["points"]]
    hits = gather(k["orgId"], k["sourceIds"], queries, 6, 16)
    return hits or (lesson_knowledge(a["lessonId"]) if a["lessonId"] else [])


def _content(k: dict, brief: drafts.KitBrief, a: dict, item: dict, hits: list, ctx: JobCtx) -> dict:
    if a["type"] == TEXT:
        ctx.report(30, "Viết bài đọc")
        return text_content(drafts.draft_text(k["orgId"], brief, item, hits), hits)
    heads = list(dict.fromkeys(h.section for h in hits))[:6]
    if a["type"] in (DECK, "video"):
        ctx.report(30, "Viết slide và ghi chú" if a["type"] == DECK else "Viết kịch bản video")
        r = drafts.draft_deck(k["orgId"], brief, item, [a["title"], *(item["points"] or heads)], hits, a["type"] != DECK)
        return deck_content(r, hits) if a["type"] == DECK else video_content(r, hits)
    so = {"character": "Chị Lan · Trưởng nhóm", "learner": brief.audience, "situation": a["summary"] or a["title"], "goals": item["points"][:3] or heads[:3] or [a["title"]]}
    ctx.report(30, "Viết lời thoại và lựa chọn")
    return scenario_content(drafts.draft_scenario(k["orgId"], brief, item, so, hits))


def mark_failed_if_final(ctx: JobCtx, artifact_id: str) -> None:
    """Lần thử cuối vẫn lỗi: đánh dấu tài liệu soạn lỗi (giao dịch riêng vì giao dịch chính sẽ rollback)"""
    if ctx.job["attempts"] >= MAX_ATTEMPTS:
        with independent():
            set_artifact(artifact_id, status="failed")


@define_job("artifact.generate")
def generate_artifact(ctx: JobCtx) -> dict | None:
    a = one(select(t.artifacts).where(t.artifacts.c.id == str(ctx.payload["artifactId"])))
    if not a:
        return None
    k = get_kit(a["orgId"], a["kitId"])
    p = (a["content"] or {}).get("plan") or {}
    try:
        ctx.report(10, "Tìm đoạn nguồn liên quan")
        item = _context(a, p)
        hits = _hits(k, a, item)
        content = _content(k, brief_of(k), a, item, hits, ctx)
        by_chunk = units_by_chunk([h.id for h in hits if h.sourceId], item["unitIds"] or None)
        set_artifact(a["id"], content={**with_unit_ids(content, by_chunk), "plan": p}, knowledgeRefs=knowledge_refs(hits, by_chunk),
                     status="published" if a["publishedVersion"] else "draft")
        return {"artifactId": a["id"]}
    except Exception:
        mark_failed_if_final(ctx, a["id"])
        raise
