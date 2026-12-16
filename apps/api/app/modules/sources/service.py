"""Tài liệu nguồn: tìm đoạn liên quan (tìm kiếm lai: vector + từ khóa bỏ dấu, gộp bằng RRF), danh sách tài liệu.
Đọc và xử lý tài liệu theo từng bước ở pipeline.py."""
import re
from dataclasses import asdict, dataclass

from sqlalchemy import and_, func, literal_column, select

from app.adapters.ai import embed
from app.shared import tables as t
from app.shared.db import many

SENSITIVE = [re.compile(p, re.I if flag else 0) for p, flag in [
    (r"\b\d{12}\b", False), (r"\b\d{9}\b", False), (r"\b0\d{9}\b", False), (r"\b\d{4}[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b", False),
    (r"mật khẩu\s*[:=]", True), (r"password\s*[:=]", True), (r"tài liệu mật|tuyệt mật|\bconfidential\b|hạn chế lưu hành", True),
]]
RRF_K = 60  # hằng số Reciprocal Rank Fusion
CANDIDATES_PER_K = 4  # mỗi cách tìm lấy k × 4 ứng viên trước khi gộp
MAX_TERMS = 32
STOPWORDS = frozenset("và của là có các cho khi được trong với một những này đó thì để từ theo không người như cũng nếu bằng hoặc tại về "
                      "the and for with that this from are was".split())
_s, _ch = t.sources.c, t.source_chunks.c


def looks_sensitive(text_: str) -> bool:
    return any(r.search(text_) for r in SENSITIVE)


def kind_of_source(s: dict) -> str:
    return s["mime"].split("/")[1] if "/" in s["mime"] else "txt"


def file_key(s: dict) -> str:
    return f"sources/{s['id']}-v{s['version']}.{kind_of_source(s)}"


@dataclass(frozen=True)
class Hit:
    id: str
    sourceId: str
    sourceName: str
    section: str
    text: str
    version: int
    score: float
    pageStart: int | None = None
    pageEnd: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


HIT_COLS = [_ch.id, _ch.sourceId, _s.name.label("sourceName"), _ch.section, _ch.text, _ch.version, _ch.pageStart, _ch.pageEnd]


def _base(org_id: str, source_ids: list[str]):  # noqa: ANN202 - câu select dựng dở
    return (select(*HIT_COLS).select_from(t.source_chunks.join(t.sources, and_(_s.id == _ch.sourceId, _s.version == _ch.version)))
            .where(_s.orgId == org_id, _ch.sourceId.in_(source_ids)))


def fts_terms(query: str) -> list[str]:
    words = [w for w in re.findall(r"\w{2,}", query.lower()) if w not in STOPWORDS]
    return list(dict.fromkeys(words))[:MAX_TERMS]


def search_by_vector(org_id: str, source_ids: list[str], v: list[float], k: int = 6) -> list[Hit]:
    if not source_ids:
        return []
    dist = _ch.embedding.cosine_distance(v)
    rows = many(_base(org_id, source_ids).add_columns((1 - dist).label("score")).where(_ch.embedding.is_not(None)).order_by(dist).limit(k))
    return [Hit(**{**r, "score": float(r["score"] or 0)}) for r in rows]


def search_by_keywords(org_id: str, source_ids: list[str], query: str, k: int = 6) -> list[Hit]:
    """Tìm theo từ khóa, không phân biệt dấu (f_unaccent), xếp theo ts_rank. Bắt được mã, tên riêng, số hiệu mà vector hay bỏ sót."""
    terms = fts_terms(query)
    if not source_ids or not terms:
        return []
    q = func.to_tsquery(literal_column("'simple'"), func.f_unaccent(" | ".join(terms)))
    rank = func.ts_rank(_ch.tsv, q)
    rows = many(_base(org_id, source_ids).add_columns(rank.label("score")).where(_ch.tsv.op("@@")(q)).order_by(rank.desc()).limit(k))
    return [Hit(**{**r, "score": float(r["score"] or 0)}) for r in rows]


def rrf(lists: list[list[Hit]], k: int) -> list[Hit]:
    """Gộp nhiều danh sách xếp hạng: điểm = Σ 1 / (RRF_K + hạng)"""
    score: dict[str, float] = {}
    first: dict[str, Hit] = {}
    for lst in lists:
        for rank, h in enumerate(lst):
            score[h.id] = score.get(h.id, 0) + 1 / (RRF_K + rank + 1)
            first.setdefault(h.id, h)
    best = sorted(score, key=lambda i: -score[i])[:k]
    return [Hit(**{**first[i].as_dict(), "score": round(score[i], 6)}) for i in best]


def hybrid_search(org_id: str, source_ids: list[str], query: str, v: list[float], k: int = 6) -> list[Hit]:
    if not source_ids:
        return []
    n = max(k * CANDIDATES_PER_K, 12)
    return rrf([search_by_vector(org_id, source_ids, v, n), search_by_keywords(org_id, source_ids, query, n)], k)


def search_sources(org_id: str, source_ids: list[str], query: str, k: int = 6) -> list[Hit]:
    """Tìm các đoạn nguồn liên quan tới câu hỏi, chỉ trong các tài liệu được phép dùng"""
    if not source_ids:
        return []
    return hybrid_search(org_id, source_ids, query, embed(org_id, [query])[0], k)


LIST_COLS = [_s.id, _s.orgId, _s.name, _s.mime, _s.version, _s.status, _s.error, _s.sensitive, _s.uploadedBy, _s.createdAt, _s.updatedAt,
             _s.pages, _s.pipeline, _s.summary, _s.keywords]


def list_sources(org_id: str) -> list[dict]:
    return many(select(*LIST_COLS).where(_s.orgId == org_id).order_by(_s.updatedAt.desc()))


def source_digest(source_ids: list[str], max_chars: int = 3000) -> str:
    """Tóm tắt các tài liệu (bước Enrich) để AI lập dàn ý thấy toàn cảnh tài liệu dài, không chỉ các đoạn tìm được"""
    if not source_ids:
        return ""
    parts = []
    for s in many(select(_s.name, _s.summary, _s.outline).where(_s.id.in_(source_ids), _s.summary != "")):
        secs = "; ".join(f"{o['title']} ({o['pages']})" if o.get("pages") else o["title"] for o in (s["outline"] or [])[:20])
        parts.append(f"- {s['name']}: {s['summary']}" + (f"\n  Các mục: {secs}" if secs else ""))
    return "\n".join(parts)[:max_chars]
