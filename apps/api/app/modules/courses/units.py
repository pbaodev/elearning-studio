"""Đơn vị kiến thức (Phase 2) dùng cho kế hoạch và soạn khóa: chọn unit của các tài liệu trong khóa, đổi unit của một bài
thành các đoạn căn cứ (Hit) để soạn item, và ghi item trích tới unit nào."""
from sqlalchemy import and_, select

from app.adapters.ai import embed
from app.modules.sources.service import Hit
from app.shared import tables as t
from app.shared.db import many

MAX_PLAN_UNITS = 120
_u, _s, _ch = t.knowledge_units.c, t.sources.c, t.source_chunks.c
UNIT_COLS = [_u.id, _u.sourceId, _u.chunkId, _u.kind, _u.title, _u.body, _u.quote, _u.section, _u.pageStart, _u.pageEnd]


def _active(source_ids: list[str]):  # noqa: ANN202 - câu select dựng dở
    return (select(*UNIT_COLS, _s.name.label("sourceName")).select_from(t.knowledge_units.join(t.sources, and_(_s.id == _u.sourceId, _s.version == _u.version)))
            .where(_u.sourceId.in_(source_ids), _u.status == "active"))


def kit_units(org_id: str, source_ids: list[str], focus: str) -> dict[str, dict]:
    """Unit của các tài liệu trong khóa (bản hiện tại, chưa bị loại vì mâu thuẫn). Nhiều quá thì lấy các unit gần mục tiêu nhất."""
    if not source_ids:
        return {}
    q = _active(source_ids).order_by(_u.sourceId, _u.pageStart.nulls_last(), _u.createdAt)
    rows = many(q.limit(MAX_PLAN_UNITS + 1))
    if len(rows) > MAX_PLAN_UNITS:
        v = embed(org_id, [focus])[0]
        near = many(_active(source_ids).order_by(_u.embedding.cosine_distance(v)).limit(MAX_PLAN_UNITS))
        keep = {r["id"] for r in near}
        rows = [r for r in many(q) if r["id"] in keep]
    return {r["id"]: r for r in rows}


def units_text(units: dict[str, dict]) -> tuple[str, dict[str, str]]:
    """Danh sách unit cho AI dạng [U1] ...; trả kèm {mã U#: id unit}"""
    codes, lines = {}, []
    for i, (uid_, u) in enumerate(units.items()):
        code = f"U{i + 1}"
        codes[code] = uid_
        pages = f" · tr. {u['pageStart']}" if u["pageStart"] else ""
        lines.append(f"[{code}] ({u['kind']}) {u['title']}: {u['body']} — {u['sourceName']} · {u['section']}{pages}")
    return "\n".join(lines), codes


def unit_hits(unit_ids: list[str]) -> list[Hit]:
    """Các đoạn nguồn chứa unit của bài: căn cứ duy nhất khi soạn item của bài (không tìm lại trong cả tài liệu)"""
    if not unit_ids:
        return []
    chunk_ids = list(dict.fromkeys(r["chunkId"] for r in many(select(_u.chunkId).where(_u.id.in_(unit_ids))) if r["chunkId"]))
    rows = {r["id"]: r for r in many(select(_ch.id, _ch.sourceId, _s.name.label("sourceName"), _ch.section, _ch.text, _ch.version, _ch.pageStart, _ch.pageEnd)
                                    .join(t.sources, _s.id == _ch.sourceId).where(_ch.id.in_(chunk_ids)))}
    return [Hit(**{**rows[c], "score": 1.0}) for c in chunk_ids if c in rows]


def units_by_chunk(chunk_ids: list[str], only: list[str] | None = None) -> dict[str, list[str]]:
    """{chunk id: [unit id]}; only: chỉ các unit của bài"""
    if not chunk_ids:
        return {}
    q = select(_u.id, _u.chunkId).where(_u.chunkId.in_(chunk_ids), _u.status == "active")
    if only is not None:
        q = q.where(_u.id.in_(only))
    out: dict[str, list[str]] = {}
    for r in many(q):
        out.setdefault(r["chunkId"], []).append(r["id"])
    return out
