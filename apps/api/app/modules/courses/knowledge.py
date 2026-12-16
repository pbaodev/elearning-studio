"""Căn cứ kiến thức khi soạn Learning Item: đoạn của Bài đọc trong bài (hoặc cả khóa) thay cho đọc lại tài liệu nguồn,
nên các item của một bài luôn khớp nhau. Khối có trích nguồn giữ nguyên tài liệu và đoạn nguồn gốc,
nên item sinh ra vẫn trích đúng tài liệu nguồn (và vẫn được báo khi tài liệu nguồn đổi).
Phase 3 thay bằng Knowledge Map + Lesson Plan (docs/GAP-ANALYSIS.md)."""
import re

from sqlalchemy import select

from app.modules.sources.service import Hit
from app.shared import tables as t
from app.shared.db import many

READING_TYPE = "qr"
READING_LABEL = "Bài đọc"
MAX_PASSAGES = 40
MAX_CHARS = 1500
SKIP_BLOCKS = ("image", "gap", "kc")
_a, _l = t.artifacts.c, t.lessons.c


def _item_text(x: object) -> str:
    return x if isinstance(x, str) else f"{x.get('t') or x.get('d') or ''}: {x.get('b') or ''}"  # type: ignore[union-attr]


def block_text(b: dict) -> str:
    """Chữ thuần của một khối (bỏ thẻ định dạng)"""
    parts = [b.get("h"), b.get("p"), b.get("intro"), *[_item_text(x) for x in b.get("items") or []], *(b.get("steps") or []),
             *[f"{c.get('f')}: {c.get('b')}" for c in b.get("cards") or []], b.get("code"),
             *([" | ".join(b["head"])] if b.get("head") else []), *[" | ".join(r) for r in b.get("rows") or []],
             *[f"{g.get('name')}: {', '.join(g.get('items') or [])}" for g in b.get("groups") or []]]
    return re.sub(r"<[^>]+>", "", "\n".join(str(p) for p in parts if p)).strip()


def _block_hit(lesson: dict, b: dict) -> Hit | None:
    txt = block_text(b)
    if b.get("t") in SKIP_BLOCKS or not txt:
        return None
    src = str(b.get("src") or "")
    parts = src.split(" · ")
    file, sec = parts[0], parts[1] if len(parts) > 1 else ""
    ref = b.get("srcRef") or {}
    return Hit(
        id=ref.get("chunkId") or b.get("id"), sourceId=ref.get("sourceId") or "", version=ref.get("version") or 0, score=1.0,
        sourceName=file if src else READING_LABEL, section=(sec or lesson["title"]) if src else lesson["title"], text=f"[{lesson['title']}] {txt}"[:MAX_CHARS],
    )


def content_hits(content: dict) -> list[Hit]:
    """Các đoạn của một nội dung dạng bài (lessons → blocks) dùng làm căn cứ"""
    hits = (_block_hit(x, b) for x in content.get("lessons") or [] if x.get("kind") == "lesson" for b in x.get("blocks") or [])
    return [h for h in hits if h][:MAX_PASSAGES]


def _readings(where: object) -> list[dict]:
    return many(select(_a.content).select_from(t.artifacts.join(t.lessons, _l.id == _a.lessonId))
                .where(where, _a.type == READING_TYPE).order_by(_l.ord, _a.ord))  # type: ignore[arg-type]


def lesson_hits(lesson_id: str) -> list[Hit]:
    """Căn cứ của một bài: các Bài đọc trong bài"""
    return [h for r in _readings(_a.lessonId == lesson_id) for h in content_hits(r["content"])][:MAX_PASSAGES]


def course_hits(kit_id: str) -> list[Hit]:
    """Căn cứ của cả khóa (đề kiểm tra cuối khóa): Bài đọc của mọi bài theo thứ tự"""
    return [h for r in _readings(_a.kitId == kit_id) for h in content_hits(r["content"])][:MAX_PASSAGES]
