"""Pipeline xử lý tài liệu nguồn, mỗi bước là một job riêng, có điểm khôi phục trong sources.pipeline.

  ingest → parse (+OCR) → structure → chunk → index → enrich → extract → map

- Xong index là tài liệu "sẵn sàng" (tìm kiếm, soạn khóa được ngay); enrich / extract / map chạy tiếp phía sau.
- parse, index, extract, map xử lý theo từng phần (trang / lô đoạn); mỗi phần là một job, lỗi phần nào thử lại phần đó.
  Bấm "Thử lại" bước lỗi thì chạy tiếp từ phần chưa xong, không làm lại các phần đã xong.
- Mỗi job kiểm tra phiên bản: tải bản mới trong lúc bản cũ đang xử lý thì job của bản cũ tự bỏ qua.
"""
import logging
import re
from collections.abc import Callable

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.adapters import ocr
from app.adapters.ai import embed
from app.adapters.parse import PageResult, is_paged, page_count, parse
from app.config import settings
from app.modules.sources import enrich, knowledge, mapping
from app.modules.sources.chunker import chunk_nodes
from app.modules.sources.service import file_key, kind_of_source, looks_sensitive
from app.modules.sources.state import set_step, step_state
from app.modules.sources.structure import Node, build_tree, merge_pages
from app.shared import tables as t
from app.shared.db import db, many, one, scalar
from app.shared.errors import conflict, must
from app.shared.jobs import MAX_ATTEMPTS, JobCtx, define_job, enqueue
from app.shared.storage import get_file

log = logging.getLogger("lms.sources")
STEPS = ("ingest", "parse", "structure", "chunk", "index", "enrich", "extract", "map")
LABELS = {"ingest": "Nhận tệp", "parse": "Đọc / OCR", "structure": "Cấu trúc", "chunk": "Chia đoạn", "index": "Lập chỉ mục",
          "enrich": "Tóm tắt", "extract": "Trích kiến thức", "map": "Đối chiếu"}
READY_AFTER = "index"
PARSE_BATCH = 25  # trang mỗi job
INDEX_BATCH = 192  # đoạn mỗi job (2 lần gọi embedding)
_s, _ch, _pg, _nd = t.sources.c, t.source_chunks.c, t.doc_pages.c, t.doc_nodes.c


class SourceError(Exception):
    """Lỗi do chính tệp (mật khẩu, quá dài, không có chữ): báo ngay cho người dùng, không tự thử lại"""


# ---------- trạng thái ----------

def initial_pipeline() -> dict:
    return {"ingest": {"status": "queued"}}


def _next(step: str) -> str | None:
    i = STEPS.index(step)
    return STEPS[i + 1] if i + 1 < len(STEPS) else None


def start(s: dict, step: str = "ingest", created_by: str | None = None) -> dict:
    """Xếp job cho một bước (bắt đầu pipeline hoặc thử lại bước lỗi)"""
    return enqueue(s["orgId"], "source.step", {"sourceId": s["id"], "version": s["version"], "step": step}, created_by)


def retry(s: dict, user_id: str) -> dict:
    """Chạy lại bước lỗi đầu tiên, từ phần chưa xong. Có trang scan chưa đọc mà nay máy chủ đã có OCR thì đọc lại
    các trang đó rồi chạy lại từ bước parse (kể cả khi tài liệu đã sẵn sàng với cảnh báo)."""
    failed = next((st for st in STEPS if step_state(s, st).get("status") == "failed"), None)
    rescan = step_state(s, "parse").get("needsOcr") or []
    if rescan and ocr.available():
        db().execute(delete(t.doc_pages).where(_pg.sourceId == s["id"], _pg.version == s["version"], _pg.page.in_(rescan)))
        pipe = {k: v for k, v in (s["pipeline"] or {}).items() if STEPS.index(k) <= STEPS.index("parse")}
        db().execute(update(t.sources).where(_s.id == s["id"]).values(pipeline=pipe))
        s = {**s, "pipeline": pipe}
        failed = "parse"
    if not failed:
        raise conflict("Tài liệu không có bước nào lỗi")
    s = set_step(s, failed, status="queued", error=None)
    if STEPS.index(failed) <= STEPS.index(READY_AFTER):
        db().execute(update(t.sources).where(_s.id == s["id"]).values(status="processing", error=None))
    return start(s, failed, user_id)


# ---------- các bước ----------

def _ingest(s: dict, ctx: JobCtx) -> bool:
    kind = kind_of_source(s)
    try:
        n = page_count(get_file(file_key(s)), kind)
    except Exception as e:
        if re.search(r"password|encrypt", str(e), re.I):
            raise SourceError("Tệp có mật khẩu, không đọc được. Bỏ mật khẩu rồi tải lại.") from e
        raise SourceError("Không đọc được tệp. Kiểm tra tệp có bị hỏng không rồi tải lại.") from e
    if n > settings().SOURCE_MAX_PAGES:
        raise SourceError(f"Tài liệu có {n} trang, tối đa {settings().SOURCE_MAX_PAGES} trang. Tách thành nhiều tệp rồi tải lại.")
    db().execute(update(t.sources).where(_s.id == s["id"]).values(pages=n if is_paged(kind) else None))
    db().execute(delete(t.doc_pages).where(_pg.sourceId == s["id"], _pg.version < s["version"]))
    db().execute(delete(t.doc_nodes).where(_nd.sourceId == s["id"], _nd.version < s["version"]))
    set_step(s, "parse", total=n if is_paged(kind) else 1, done=0)
    return False


def _save_page(s: dict, r: PageResult) -> None:
    stmt = pg_insert(t.doc_pages).values(sourceId=s["id"], version=s["version"], page=r.page, elements=r.elements, ocr=r.ocr)
    db().execute(stmt.on_conflict_do_update(index_elements=["source_id", "version", "page"], set_={"elements": r.elements, "ocr": r.ocr}))


def _parse(s: dict, ctx: JobCtx) -> bool:
    """Đọc các trang chưa có trong doc_pages, mỗi job tối đa PARSE_BATCH trang"""
    kind = kind_of_source(s)
    state = step_state(s, "parse")
    total = int(state.get("total") or 1)
    present = {r["page"] for r in many(select(_pg.page).where(_pg.sourceId == s["id"], _pg.version == s["version"]))}
    missing = [p for p in (range(1, total + 1) if is_paged(kind) else [0]) if p not in present]
    batch = missing[:PARSE_BATCH]
    if batch:
        ctx.report(10, f"Đọc trang {batch[0]}–{batch[-1]}/{total}" if is_paged(kind) else "Đọc tệp")
    needs = [p for p in state.get("needsOcr") or [] if p not in batch]
    ocred = int(state.get("ocrPages") or 0)
    buf = get_file(file_key(s))
    for p in batch:
        for r in (parse(buf, kind, p - 1, p) if is_paged(kind) else parse(buf, kind)):
            _save_page(s, r)
            needs += [r.page] if r.needs_ocr else []
            ocred += 1 if r.ocr else 0
    done = len(present) + len(batch)
    warn = None
    if needs:
        warn = (f"{len(needs)} trang là ảnh scan chưa đọc được: máy chủ chưa cài OCR (Tesseract)" if not ocr.available()
                else f"{len(needs)} trang không đọc được chữ")
    set_step(s, "parse", done=done, needsOcr=sorted(needs)[:500], ocrPages=ocred, warning=warn, progress=round(100 * done / max(1, total)))
    return len(missing) > len(batch)


def _all_pages(s: dict) -> list[list[dict]]:
    return [r["elements"] for r in many(select(_pg.elements).where(_pg.sourceId == s["id"], _pg.version == s["version"]).order_by(_pg.page))]


def _structure(s: dict, ctx: JobCtx) -> bool:
    nodes = build_tree(merge_pages(_all_pages(s)))
    if sum(len(n.text) for n in nodes) < 30:
        needs = step_state(s, "parse").get("needsOcr")
        if needs and not ocr.available():
            raise SourceError("Tài liệu là bản scan (ảnh) và máy chủ chưa cài OCR. Cài Tesseract (brew install tesseract tesseract-lang) rồi bấm Thử lại.")
        raise SourceError("Không đọc được chữ trong tệp")
    db().execute(delete(t.doc_nodes).where(_nd.sourceId == s["id"], _nd.version == s["version"]))
    db().execute(t.doc_nodes.insert(), [
        {"id": n.id, "sourceId": s["id"], "version": s["version"], "ord": n.ord, "parentId": n.parentId, "kind": n.kind, "level": n.level,
         "text": n.text, "pageStart": n.pageStart, "pageEnd": n.pageEnd, "path": n.path, "meta": n.meta} for n in nodes])
    full = "\n\n".join(n.text for n in nodes)
    db().execute(update(t.sources).where(_s.id == s["id"]).values(text=full, sensitive=looks_sensitive(full)))
    set_step(s, "structure", nodes=len(nodes), headings=sum(1 for n in nodes if n.kind == "heading"))
    return False


def load_nodes(source_id: str, version: int) -> list[Node]:
    rows = many(select(t.doc_nodes).where(_nd.sourceId == source_id, _nd.version == version).order_by(_nd.ord))
    return [Node(r["id"], r["ord"], r["parentId"], r["kind"], r["level"], r["text"], r["pageStart"], r["pageEnd"], r["path"], r["meta"]) for r in rows]


def _chunk(s: dict, ctx: JobCtx) -> bool:
    chunks = chunk_nodes(load_nodes(s["id"], s["version"]))
    db().execute(delete(t.source_chunks).where(_ch.sourceId == s["id"], _ch.version == s["version"]))
    if chunks:
        db().execute(t.source_chunks.insert(), [
            {"sourceId": s["id"], "version": s["version"], "ord": i, "section": c.section, "text": c.text, "sectionPath": c.path,
             "pageStart": c.pageStart, "pageEnd": c.pageEnd, "tokens": c.tokens, "hasTable": c.hasTable, "spans": c.spans}
            for i, c in enumerate(chunks)])
    set_step(s, "chunk", chunks=len(chunks), tables=sum(1 for c in chunks if c.hasTable))
    return False


def _index(s: dict, ctx: JobCtx) -> bool:
    """Tạo vector cho các đoạn chưa có (từng lô). Chỉ mục từ khóa (tsv) do CSDL tự tính khi ghi đoạn."""
    todo = many(select(_ch.id, _ch.section, _ch.text).where(_ch.sourceId == s["id"], _ch.version == s["version"], _ch.embedding.is_(None))
                .order_by(_ch.ord).limit(INDEX_BATCH))
    if todo:
        vecs = embed(s["orgId"], [f"{s['name']} · {c['section']}\n{c['text']}" for c in todo])
        for c, v in zip(todo, vecs, strict=True):
            db().execute(update(t.source_chunks).where(_ch.id == c["id"]).values(embedding=v))
    left = scalar(select(func.count()).select_from(t.source_chunks).where(_ch.sourceId == s["id"], _ch.version == s["version"], _ch.embedding.is_(None))) or 0
    total = scalar(select(func.count()).select_from(t.source_chunks).where(_ch.sourceId == s["id"], _ch.version == s["version"])) or 0
    set_step(s, "index", done=total - left, total=total, progress=round(100 * (total - left) / max(1, total)))
    return left > 0


STEP_FNS: dict[str, Callable[[dict, JobCtx], bool]] = {
    "ingest": _ingest, "parse": _parse, "structure": _structure, "chunk": _chunk, "index": _index,
    "enrich": lambda s, ctx: enrich.run(s), "extract": lambda s, ctx: knowledge.run(s), "map": lambda s, ctx: mapping.run(s),
}


def _friendly(e: Exception) -> str:
    if isinstance(e, SourceError):
        return str(e)
    return f"Lỗi khi xử lý: {str(e)[:300]}"


def _fail(s: dict, step: str, msg: str) -> None:
    s = set_step(s, step, status="failed", error=msg)
    if STEPS.index(step) <= STEPS.index(READY_AFTER):
        db().execute(update(t.sources).where(_s.id == s["id"]).values(status="failed", error=msg))


def run_step(s: dict, step: str, ctx: JobCtx) -> dict:
    s = set_step(s, step, status="running", error=None)
    sp = db().begin_nested()
    try:
        more = STEP_FNS[step](s, ctx)
        sp.commit()
    except Exception as e:
        sp.rollback()
        if not isinstance(e, SourceError) and ctx.job.get("attempts", MAX_ATTEMPTS) < MAX_ATTEMPTS:
            raise  # lỗi tạm (mạng, AI): job tự thử lại phần này
        log.warning("source %s bước %s lỗi: %s", s["id"], step, e)
        _fail(must(one(select(t.sources).where(_s.id == s["id"]))), step, _friendly(e))
        return {"step": step, "error": _friendly(e)}
    s = must(one(select(t.sources).where(_s.id == s["id"])))
    if more:
        set_step(s, step, status="running")
        start(s, step)
        return {"step": step, "more": True}
    s = set_step(s, step, status="done", progress=100, error=None)
    if step == READY_AFTER:
        db().execute(update(t.sources).where(_s.id == s["id"]).values(status="ready", error=None))
    nxt = _next(step)
    if nxt:
        set_step(s, nxt, status="queued")
        start(s, nxt)
    return {"step": step}


@define_job("source.step")
def _job(ctx: JobCtx) -> dict:
    s = one(select(t.sources).where(_s.id == str(ctx.payload["sourceId"])))
    if not s or s["version"] != ctx.payload.get("version"):
        return {"skipped": "Tài liệu đã bị xóa hoặc có bản mới"}
    step = str(ctx.payload["step"])
    ctx.report(5, LABELS.get(step, step))
    return run_step(s, step, ctx)


@define_job("source.process")
def _legacy(ctx: JobCtx) -> dict:
    """Job cũ (trước pipeline): chuyển sang bước đầu của pipeline"""
    s = one(select(t.sources).where(_s.id == str(ctx.payload["sourceId"])))
    if s:
        start(s)
    return {}


class _QuietCtx(JobCtx):
    def report(self, progress: int, message: str) -> None:
        """chạy ngay trong seed, không có job để ghi tiến độ"""


def process_text_now(source_id: str) -> int:
    """Seed / tài liệu đã có chữ: dựng cấu trúc, chia đoạn, lập chỉ mục ngay; tóm tắt, trích kiến thức chạy nền sau đó"""
    from app.adapters.parse import text_elements
    s = must(one(select(t.sources).where(_s.id == source_id)))
    _save_page(s, PageResult(0, text_elements(s["text"], None, markdown=True)))
    pipe = {st: {"status": "done"} for st in STEPS[: STEPS.index(READY_AFTER) + 1]}
    db().execute(update(t.sources).where(_s.id == s["id"]).values(pipeline=pipe))
    s = {**s, "pipeline": pipe}
    ctx = _QuietCtx({"id": "", "payload": {}, "attempts": MAX_ATTEMPTS})
    _structure(s, ctx)
    _chunk(s, ctx)
    while _index(must(one(select(t.sources).where(_s.id == s["id"]))), ctx):
        pass
    s = set_step(must(one(select(t.sources).where(_s.id == s["id"]))), "index", status="done")
    s = set_step(s, "enrich", status="queued")
    start(s, "enrich")
    return int(scalar(select(func.count()).select_from(t.source_chunks).where(_ch.sourceId == s["id"])) or 0)
