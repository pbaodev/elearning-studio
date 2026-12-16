"""Job nền soạn khóa: chi tiết (kit.draft), dàn ý các bài (kit.outline), soạn một Learning Item (artifact.generate)."""
from sqlalchemy import select

from app.modules.courses import drafts
from app.modules.courses.content import deck_content, qr_content, scenario_content, video_content
from app.modules.courses.knowledge import lesson_hits
from app.modules.courses.service import brief_of, gather, get_kit, patch_kit, set_artifact
from app.shared import tables as t
from app.shared.db import independent, many, one
from app.shared.jobs import MAX_ATTEMPTS, JobCtx, define_job

READING_LESSONS = 1  # mỗi Bài đọc ứng với một bài học
MAX_LEVEL = 3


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
    r = drafts.draft_details(k["orgId"], goal, skills, hits, [s["name"] for s in srcs], [s["name"] for s in srcs if s["sensitive"]])
    skill_ok = any(s["id"] == r["skillId"] for s in skills)
    patch_kit(k["id"], {
        "title": r["title"], "goal": r["desc"],
        "skillId": k["skillId"] or (r["skillId"] if skill_ok else None),
        "level": k["level"] or min(MAX_LEVEL, max(1, r["level"])),
    }, {
        "audience": r["audience"], "goals": r["goals"], "takeaways": r["takeaways"], "metrics": r["metrics"], "practice": r["practice"],
        "warnings": r["warnings"], "job": None,
    })
    return {"kitId": k["id"]}


@define_job("kit.outline")
def draft_outline(ctx: JobCtx) -> dict:
    """Dàn ý của khóa: các bài học và ý chính của từng bài"""
    k = get_kit(ctx.job["orgId"], str(ctx.payload["kitId"]))
    brief = brief_of(k)
    ctx.report(20, "Lập dàn ý các bài học")
    hits = gather(k["orgId"], k["sourceIds"], [brief.goal, *brief.goals[:3]], 5, 12)
    outline = drafts.draft_outline(k["orgId"], "course", brief, {"title": k["title"], "summary": k["goal"]}, hits)
    patch_kit(k["id"], {"stage": "outline"}, {"outline": outline, "job": None})
    return {"kitId": k["id"]}


def _sections(outline: dict) -> list[dict]:
    return outline.get("sections") or []


def _reading_content(k: dict, brief: drafts.KitBrief, a: dict, p: dict, ctx: JobCtx) -> dict:
    """Bài đọc: soạn thẳng từ tài liệu nguồn theo ý chính của bài"""
    ctx.report(10, "Tìm đoạn nguồn liên quan")
    secs = _sections(p.get("outline") or {}) or [{"t": a["title"], "items": [p["summary"]] if p.get("summary") else []}]
    queries = [f"{s['t']}. {'. '.join(s['items'])}" for s in secs]
    hits = gather(k["orgId"], k["sourceIds"], queries, 6, 16)
    ctx.report(30, "Viết bài đọc")
    r = drafts.draft_qr(k["orgId"], brief, p, {"sections": secs[:READING_LESSONS]}, hits, "reading")
    return qr_content(r, k, hits, bool(k["sourceIds"]), max_lessons=READING_LESSONS, quiz=False)


def _item_hits(k: dict, a: dict, p: dict) -> list:
    """Căn cứ của item: Bài đọc trong cùng bài; bài chưa có Bài đọc thì tìm trong tài liệu nguồn"""
    hits = lesson_hits(a["lessonId"]) if a["lessonId"] else []
    return hits or gather(k["orgId"], k["sourceIds"], [f"{a['title']}. {p.get('summary') or ''}"], 6, 12)


def _format_content(k: dict, brief: drafts.KitBrief, a: dict, p: dict, ctx: JobCtx) -> dict:
    """Slide, video, tình huống: soạn từ Bài đọc của bài"""
    ctx.report(10, "Đọc bài đọc của bài học")
    hits = _item_hits(k, a, p)
    o = p.get("outline") or {}
    heads = list(dict.fromkeys(h.section for h in hits))[:6]
    if p["type"] in ("deck", "video"):
        titles = (o.get("slides") if p["type"] == "deck" else o.get("chapters")) or [a["title"], *heads]
        ctx.report(30, "Viết slide và ghi chú" if p["type"] == "deck" else "Viết kịch bản video")
        r = drafts.draft_deck(k["orgId"], brief, p, titles, hits, p["type"] == "video")
        return deck_content(r, hits) if p["type"] == "deck" else video_content(r, hits)
    so = {"character": o.get("character") or "Chị Lan · Trưởng nhóm", "learner": o.get("learner") or brief.audience,
          "situation": o.get("situation") or p.get("summary") or a["title"], "goals": o.get("goals") or heads[:3] or [a["title"]]}
    ctx.report(30, "Viết lời thoại và lựa chọn")
    return scenario_content(drafts.draft_scenario(k["orgId"], brief, p, so, hits))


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
        build = _reading_content if p["type"] == "qr" else _format_content
        content = build(k, brief_of(k), a, p, ctx)
        set_artifact(a["id"], content={**content, "plan": p}, status="published" if a["publishedVersion"] else "draft")
        return {"artifactId": a["id"]}
    except Exception:
        mark_failed_if_final(ctx, a["id"])
        raise
