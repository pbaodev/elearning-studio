"""Bước Extract: trích đơn vị kiến thức (khái niệm, định nghĩa, quy trình, quy định, sự kiện, cảnh báo) từ từng đoạn.

Mỗi đơn vị phải kèm câu trích nguyên văn từ đoạn nguồn. Câu trích được kiểm lại: chỉ giữ khi khớp 100% với đoạn
(sau khi chuẩn hóa Unicode NFC và khoảng trắng); không khớp thì bỏ và đếm vào "rejected". Trang của đơn vị lấy theo
đúng vị trí câu trích trong đoạn (spans), nên ý nằm ở trang 4 của đoạn tr. 3–4 được ghi tr. 4.
"""
import re
import unicodedata
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import delete, select, update

from app.adapters.ai import ai_json, embed
from app.modules.sources.chunker import SENTENCE, pages_of
from app.modules.sources.state import set_step, step_state
from app.modules.sources.structure import section_label
from app.shared import tables as t
from app.shared.db import db, many

UNIT_KINDS = ("concept", "definition", "procedure", "rule", "fact", "warning")
CHUNKS_PER_CALL = 6
CALLS_PER_JOB = 4
MIN_QUOTE_CHARS = 12
MOCK_UNITS_PER_CHUNK = 2
_ch, _u = t.source_chunks.c, t.knowledge_units.c
STRIP = " \t\n\"'“”‘’«»…"


class UnitOut(BaseModel):
    chunk: int
    kind: Literal["concept", "definition", "procedure", "rule", "fact", "warning"]
    title: str
    body: str
    quote: str


class UnitsOut(BaseModel):
    units: list[UnitOut]


SYSTEM = """Bạn trích đơn vị kiến thức từ tài liệu đào tạo nội bộ để soạn khóa học.
Mỗi đơn vị: kind (concept | definition | procedure | rule | fact | warning), title ngắn, body diễn giải 1–2 câu,
quote là MỘT câu hoặc cụm câu CHÉP NGUYÊN VĂN từ đoạn (không sửa chữ, không thêm dấu "…", không gộp hai chỗ khác nhau).
chunk là số của đoạn [Cn]. Mỗi đoạn 0–4 đơn vị; bỏ qua đoạn không có kiến thức (mục lục, lời chào).
Chỉ dùng thông tin trong đoạn."""


def _norm_map(s: str) -> tuple[str, list[int]]:
    """Chuẩn hóa NFC + gộp khoảng trắng; trả kèm vị trí gốc của từng ký tự để tìm lại trang"""
    out, idx, space = [], [], False
    for i, ch in enumerate(unicodedata.normalize("NFC", s)):
        if ch.isspace():
            if out and not space:
                out.append(" ")
                idx.append(i)
            space = True
            continue
        space = False
        out.append(ch)
        idx.append(i)
    return "".join(out), idx


def locate_quote(quote: str, text_: str) -> tuple[int, int] | None:
    """Vị trí [đầu, cuối) của câu trích trong đoạn gốc; None khi không khớp nguyên văn"""
    q = _norm_map(quote.strip(STRIP))[0].strip()
    if len(q) < MIN_QUOTE_CHARS:
        return None
    norm, idx = _norm_map(text_)
    at = norm.find(q)
    if at < 0:
        return None
    return idx[at], idx[at + len(q) - 1] + 1


def _guess_kind(s: str) -> str:
    low = s.lower()
    if re.search(r"lưu ý|cảnh báo|nghiêm cấm|tuyệt đối không", low):
        return "warning"
    if re.search(r"\bphải\b|không được|bắt buộc|tối đa|tối thiểu", low):
        return "rule"
    if re.search(r"\bbước\b|thực hiện|chạy lệnh|quy trình", low):
        return "procedure"
    if " là " in low:
        return "definition"
    return "fact"


def mock_units(chunks: list[dict]) -> dict:
    """AI giả lập: lấy các câu đủ dài của đoạn chữ, câu trích chính là câu đó"""
    units = []
    for i, c in enumerate(chunks):
        if c["hasTable"]:
            continue
        sents = [x.strip() for x in SENTENCE.split(c["text"]) if len(x.strip()) >= 40 and len(x.split()) >= 6]
        for s in sents[:MOCK_UNITS_PER_CHUNK]:
            one_line = re.sub(r"\s+", " ", s)
            units.append({"chunk": i + 1, "kind": _guess_kind(one_line), "title": " ".join(one_line.split()[:8]), "body": one_line, "quote": s})
    return {"units": units}


def _extract(s: dict, chunks: list[dict]) -> tuple[list[dict], int]:
    r = ai_json(org_id=s["orgId"], feature="source.extract", schema=UnitsOut, system=SYSTEM,
                input="\n\n".join(f"[C{i + 1}] ({c['section']})\n{c['text']}" for i, c in enumerate(chunks)),
                mock=lambda: mock_units(chunks))
    kept, rejected = [], 0
    for u in r["units"]:
        c = chunks[u["chunk"] - 1] if 1 <= u["chunk"] <= len(chunks) else None
        at = locate_quote(u["quote"], c["text"]) if c else None
        if not c or not at:
            rejected += 1
            continue
        ps, pe = pages_of(c["text"], c["spans"] or [], *at)
        kept.append({"orgId": s["orgId"], "sourceId": s["id"], "version": s["version"], "chunkId": c["id"], "kind": u["kind"],
                     "title": u["title"].strip()[:200], "body": u["body"].strip(), "quote": c["text"][at[0]:at[1]],
                     "section": section_label(c["sectionPath"]) if c.get("sectionPath") else c["section"], "pageStart": ps, "pageEnd": pe})
    return kept, rejected


def run(s: dict) -> bool:
    state = step_state(s, "extract")
    if "done" not in state:
        # lần đầu cho phiên bản này: đơn vị của bản cũ không còn dùng, đơn vị dở dang của bản này làm lại
        db().execute(update(t.knowledge_units).where(_u.sourceId == s["id"], _u.version < s["version"]).values(status="archived"))
        db().execute(delete(t.knowledge_units).where(_u.sourceId == s["id"], _u.version == s["version"]))
    done = int(state.get("done", -1))
    chunks = many(select(_ch.id, _ch.ord, _ch.section, _ch.sectionPath, _ch.text, _ch.spans, _ch.hasTable)
                  .where(_ch.sourceId == s["id"], _ch.version == s["version"], _ch.ord > done).order_by(_ch.ord)
                  .limit(CHUNKS_PER_CALL * CALLS_PER_JOB + 1))
    work, more = chunks[:CHUNKS_PER_CALL * CALLS_PER_JOB], len(chunks) > CHUNKS_PER_CALL * CALLS_PER_JOB
    accepted, rejected = int(state.get("accepted", 0)), int(state.get("rejected", 0))
    for i in range(0, len(work), CHUNKS_PER_CALL):
        kept, bad = _extract(s, work[i:i + CHUNKS_PER_CALL])
        rejected += bad
        if kept:
            vecs = embed(s["orgId"], [f"{u['title']}\n{u['body']}" for u in kept])
            db().execute(t.knowledge_units.insert(), [{**u, "embedding": v} for u, v in zip(kept, vecs, strict=True)])
            accepted += len(kept)
    last = work[-1]["ord"] if work else done
    set_step(s, "extract", done=last, accepted=accepted, rejected=rejected)
    return more
