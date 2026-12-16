"""Bước Enrich: tóm tắt từng mục lớn (map) rồi gộp thành tóm tắt cả tài liệu + từ khóa (reduce).
Tóm tắt giúp AI lập dàn ý khóa học thấy toàn cảnh tài liệu dài, thay vì chỉ thấy vài đoạn tìm được."""
import re
from collections import Counter

from pydantic import BaseModel
from sqlalchemy import select, update

from app.adapters.ai import ai_json
from app.modules.sources.structure import INTRO, pages_label
from app.shared import tables as t
from app.shared.db import db, many
from app.shared.text import fold

SECTIONS_PER_CALL = 8
SECTION_CHARS = 2500
CHUNKS_PER_GROUP = 10  # tài liệu không có tiêu đề: gom 10 đoạn liền nhau thành một phần
MAX_KEYWORDS = 12
_ch = t.source_chunks.c


class SectionSummary(BaseModel):
    i: int
    summary: str


class SectionSummaries(BaseModel):
    sections: list[SectionSummary]


class DocSummary(BaseModel):
    summary: str
    keywords: list[str]


def _groups(chunks: list[dict]) -> list[dict]:
    """Nhóm đoạn theo mục cấp 1; tài liệu phẳng (không tiêu đề) thì nhóm theo số đoạn"""
    groups: list[dict] = []
    for c in chunks:
        title = (c["sectionPath"] or [INTRO])[0]
        if not groups or groups[-1]["title"] != title:
            groups.append({"title": title, "chunks": []})
        groups[-1]["chunks"].append(c)
    if len(groups) == 1 and len(chunks) > CHUNKS_PER_GROUP:
        groups = [{"title": "", "chunks": chunks[i:i + CHUNKS_PER_GROUP]} for i in range(0, len(chunks), CHUNKS_PER_GROUP)]
    out = []
    for g in groups:
        pages = [p for c in g["chunks"] for p in (c["pageStart"], c["pageEnd"]) if p]
        pl = pages_label(min(pages), max(pages)) if pages else ""
        out.append({"title": g["title"] or pl or INTRO, "pages": pl, "text": "\n".join(c["text"] for c in g["chunks"])[:SECTION_CHARS]})
    return out


def _first_sentences(text_: str, n: int = 2) -> str:
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text_).strip())
    return " ".join(parts[:n])[:400]


def _keywords(text_: str) -> list[str]:
    words = [w for w in re.findall(r"\w{4,}", text_.lower()) if not w.isdigit()]
    common = Counter(fold(w) for w in words).most_common(MAX_KEYWORDS)
    return [w for w, _ in common]


def run(s: dict) -> bool:
    chunks = many(select(_ch.text, _ch.sectionPath, _ch.pageStart, _ch.pageEnd).where(_ch.sourceId == s["id"], _ch.version == s["version"]).order_by(_ch.ord))
    groups = _groups(chunks)
    for i in range(0, len(groups), SECTIONS_PER_CALL):
        batch = groups[i:i + SECTIONS_PER_CALL]
        r = ai_json(
            org_id=s["orgId"], feature="source.enrich", schema=SectionSummaries,
            system="Tóm tắt từng mục của tài liệu nội bộ, mỗi mục 1–2 câu tiếng Việt, chỉ dùng thông tin trong mục. Trả đúng chỉ số i của mục.",
            input="\n\n".join(f"[{j}] {g['title']}\n{g['text']}" for j, g in enumerate(batch)),
            mock=lambda b=batch: {"sections": [{"i": j, "summary": _first_sentences(g["text"])} for j, g in enumerate(b)]})
        by_i = {x["i"]: x["summary"] for x in r["sections"]}
        for j, g in enumerate(batch):
            g["summary"] = by_i.get(j, "")
    outline = [{"title": g["title"], "pages": g["pages"], "summary": g.get("summary", "")} for g in groups]
    digest = "\n".join(f"- {o['title']}: {o['summary']}" for o in outline)[:8000]
    doc = ai_json(
        org_id=s["orgId"], feature="source.enrich", schema=DocSummary,
        system=f"Viết tóm tắt cả tài liệu (3–5 câu tiếng Việt) từ tóm tắt các mục, và tối đa {MAX_KEYWORDS} từ khóa chính.",
        input=f"Tài liệu: {s['name']}\n{digest}",
        mock=lambda: {"summary": " ".join(o["summary"] for o in outline[:3])[:600], "keywords": _keywords(" ".join(c["text"] for c in chunks))})
    db().execute(update(t.sources).where(t.sources.c.id == s["id"]).values(
        summary=doc["summary"], keywords=doc["keywords"][:MAX_KEYWORDS], outline=outline))
    return False
