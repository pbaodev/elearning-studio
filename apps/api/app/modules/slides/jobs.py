"""Job nền soạn bộ slide theo dàn ý đã duyệt."""
from sqlalchemy import select

from app.modules.courses.service import gather
from app.modules.slides import ai
from app.modules.slides.service import write
from app.shared import tables as t
from app.shared.db import independent, one
from app.shared.jobs import MAX_ATTEMPTS, JobCtx, define_job

HITS_PER_SLIDE, MAX_HITS = 3, 18


def slide_queries(outline: list[dict]) -> list[str]:
    return [f"{s['title']}. {' '.join(s.get('points') or [])}" for s in outline[1:]] or [s["title"] for s in outline]


@define_job("slides.generate")
def generate_slides(ctx: JobCtx) -> dict | None:
    p = one(select(t.presentations).where(t.presentations.c.id == str(ctx.payload["presentationId"])))
    if not p:
        return None
    try:
        brief = p["brief"] or {}
        ctx.report(15, "Tìm đoạn nguồn cho từng slide")
        hits = gather(p["orgId"], brief.get("sourceIds") or [], slide_queries(p["outline"]), HITS_PER_SLIDE, MAX_HITS)
        ctx.report(40, "Viết slide và ghi chú người trình bày")
        slides = ai.draft_slides(p["orgId"], brief, p["outline"], hits)
        write(p, content={"slides": slides}, status="ready", jobId=None)
        return {"presentationId": p["id"], "slides": len(slides)}
    except Exception:
        if ctx.job["attempts"] >= MAX_ATTEMPTS:
            with independent():
                write(p, status="failed", jobId=None)
        raise
