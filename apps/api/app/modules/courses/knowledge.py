"""Kiến thức đã dạy trong khóa, dùng làm căn cứ khi ra Quiz và để ghi knowledge refs của item.

Các Learning Item trong một bài ngang hàng nhau: Bài đọc, Slide, Video, Tình huống, Thực hành đều có thể là nơi dạy kiến thức.
Kiến thức của một bài là các đoạn của mọi item trong bài (trừ Quiz). Item mới trong bài vẫn soạn từ tài liệu nguồn
(retrieval), không soạn lại từ một item khác. Phase 3 thay bằng Knowledge Map + Lesson Plan (docs/GAP-ANALYSIS.md).
"""
import re
from collections.abc import Iterator

from sqlalchemy import select

from app.modules.courses.items import DECK, EXERCISE, QUIZ, SCENARIO, TEXT, TYPE_NAMES, VIDEO
from app.modules.sources.service import Hit
from app.shared import tables as t
from app.shared.db import many

MAX_PASSAGES = 40
MAX_CHARS = 1500
SKIP_BLOCKS = ("image", "gap", "kc")
_a, _l = t.artifacts.c, t.lessons.c


def _item_text(x: object) -> str:
    return x if isinstance(x, str) else f"{x.get('t') or x.get('d') or ''}: {x.get('b') or ''}"  # type: ignore[union-attr]


def _plain(parts: list[object]) -> str:
    return re.sub(r"<[^>]+>", "", "\n".join(str(p) for p in parts if p)).strip()


def block_text(b: dict) -> str:
    """Chữ thuần của một khối (bỏ thẻ định dạng)"""
    return _plain([b.get("h"), b.get("p"), b.get("intro"), *[_item_text(x) for x in b.get("items") or []], *(b.get("steps") or []),
                   *[f"{c.get('f')}: {c.get('b')}" for c in b.get("cards") or []], b.get("code"),
                   *([" | ".join(b["head"])] if b.get("head") else []), *[" | ".join(r) for r in b.get("rows") or []],
                   *[f"{g.get('name')}: {', '.join(g.get('items') or [])}" for g in b.get("groups") or []]])


def slide_text(s: dict) -> str:
    return _plain([s.get("title"), s.get("sub"), *(s.get("items") or []), *[" | ".join(r) for r in s.get("rows") or []], s.get("quote"), s.get("notes")])


def _scene_text(s: dict) -> str:
    cards = [c.get("text") for c in s.get("cards") or []] + [f"{x.get('t')}: {x.get('reply')}" for c in s.get("cards") or [] for x in c.get("choices") or []]
    return _plain([s.get("title"), s.get("goal"), *cards])


def _parts(item_type: str, content: dict) -> Iterator[tuple[dict, str]]:
    """(phần có thể mang trích nguồn, chữ của phần) theo từng loại item"""
    if item_type == TEXT:
        yield from ((b, block_text(b)) for b in content.get("blocks") or [] if b.get("t") not in SKIP_BLOCKS)
    elif item_type in (DECK, VIDEO):
        yield from ((s, slide_text(s)) for s in content.get("slides") or [])
    elif item_type == SCENARIO:
        yield from ((s, _scene_text(s)) for s in content.get("scenes") or [])
    elif item_type == EXERCISE:
        yield from ((s, _plain([s.get("title"), s.get("text")])) for s in content.get("steps") or [])


def item_hits(item_type: str, title: str, content: dict) -> list[Hit]:
    """Các đoạn kiến thức của một item; đoạn có trích nguồn giữ đúng tài liệu và đoạn nguồn gốc"""
    out = []
    for part, txt in _parts(item_type, content):
        if not txt:
            continue
        src = str(part.get("src") or "")
        file, _, sec = src.partition(" · ")
        ref = part.get("srcRef") or {}
        where = f"{TYPE_NAMES[item_type]}: {title}"
        out.append(Hit(id=ref.get("chunkId") or part.get("id") or "", sourceId=ref.get("sourceId") or "", version=ref.get("version") or 0, score=1.0,
                       sourceName=file if src else where, section=sec or title, text=f"[{where}] {txt}"[:MAX_CHARS]))
    return out


def _taught(where: object) -> list[Hit]:
    rows = many(select(_a.type, _a.title, _a.content).select_from(t.artifacts.join(t.lessons, _l.id == _a.lessonId))
                .where(where, _a.type != QUIZ).order_by(_l.ord, _a.ord))  # type: ignore[arg-type]
    return [h for r in rows for h in item_hits(r["type"], r["title"], r["content"] or {})][:MAX_PASSAGES]


def lesson_knowledge(lesson_id: str) -> list[Hit]:
    """Kiến thức đã dạy trong một bài: căn cứ của Kiểm tra nhanh / Kiểm tra cuối bài"""
    return _taught(_a.lessonId == lesson_id)


def course_knowledge(kit_id: str) -> list[Hit]:
    """Kiến thức đã dạy trong cả khóa: căn cứ của Đánh giá cuối khóa"""
    return _taught(_a.kitId == kit_id)


def knowledge_refs(hits: list[Hit], units: dict[str, list[str]] | None = None) -> list[dict]:
    """Đoạn tài liệu nguồn item dựa vào (không trùng), kèm trang và các đơn vị kiến thức trong đoạn; ghi vào artifacts.knowledge_refs"""
    seen: dict[str, dict] = {}
    for h in hits:
        if h.sourceId and h.id not in seen:
            seen[h.id] = {"sourceId": h.sourceId, "chunkId": h.id, "section": h.section, "version": h.version,
                          **({"pageStart": h.pageStart, "pageEnd": h.pageEnd} if h.pageStart else {}),
                          **({"unitIds": (units or {})[h.id]} if (units or {}).get(h.id) else {})}
    return list(seen.values())


def with_unit_ids(content: object, units: dict[str, list[str]]) -> object:
    """Gắn id đơn vị kiến thức vào mọi trích nguồn (srcRef) của nội dung theo đoạn nguồn được trích"""
    if isinstance(content, list):
        return [with_unit_ids(x, units) for x in content]
    if not isinstance(content, dict):
        return content
    out = {k: with_unit_ids(v, units) for k, v in content.items()}
    ref = out.get("srcRef")
    if isinstance(ref, dict) and units.get(ref.get("chunkId")):
        out["srcRef"] = {**ref, "unitIds": units[ref["chunkId"]]}
    return out
