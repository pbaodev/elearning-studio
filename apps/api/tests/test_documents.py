"""Phase 2 - Document Understanding: đọc nhiều định dạng, OCR, cây cấu trúc, chia đoạn, trang trích dẫn, tài liệu dài
xử lý theo phần và thử lại, tìm kiếm lai, đơn vị kiến thức có trích dẫn đã kiểm, trùng / mâu thuẫn giữa các nguồn."""
import doc_fixtures as F
import pytest
from helpers import drain_jobs
from sqlalchemy import func, select

from app.adapters import ocr
from app.adapters import parse as P
from app.adapters.parse import parse, text_elements
from app.modules.sources import knowledge
from app.modules.sources.chunker import MAX_TOKENS, OVERLAP_TOKENS, Chunk, chunk_nodes, pages_of, tokens
from app.modules.sources.knowledge import locate_quote
from app.modules.sources.service import Hit, rrf, search_by_keywords, search_sources
from app.modules.sources.structure import build_tree, merge_pages, outline_snapshot
from app.shared import tables as t
from app.shared.db import many, scalar, unit_of_work

PDF_MIME, MD = "application/pdf", "text/markdown"


def tree_of(buf: bytes, kind: str) -> list[str]:
    return outline_snapshot(build_tree(merge_pages([p.elements for p in parse(buf, kind)])))


def nodes_of(buf: bytes, kind: str):  # noqa: ANN201
    return build_tree(merge_pages([p.elements for p in parse(buf, kind)]))


# ---------- bộ tài liệu mẫu + ảnh chụp cây cấu trúc ----------

def test_pdf_structure_snapshot():
    assert tree_of(F.policy_pdf(), "pdf") == [
        "heading h1: 1. Introduction [tr. 1]",
        "  para: This runbook explains how the platform team hand [tr. 1]",
        "heading h1: 2. Rollback policy [tr. 1]",
        "  para: Rollback must start within 15 minutes when a rel [tr. 1–2]",  # đoạn kéo sang trang 2 được nối lại
        "  heading h2: 2.1 Response levels [tr. 2]",
        "    table: Level | Response time | Owner [tr. 2]",
        "    para: Escalate to the team lead when P1 lasts longer t [tr. 2]",
        "heading h1: 3. Contacts [tr. 3]",
        "  para: Call the duty phone first, then post in the inci [tr. 3]",
    ]


def test_docx_pptx_xlsx_markdown_structure_snapshots():
    assert tree_of(F.policy_docx(), "docx") == [
        "heading h1: Quy định nghỉ phép [tr. 1]",
        "  para: Nhân viên chính thức có 12 ngày phép năm. [tr. 1]",
        "  heading h2: Cách đăng ký [tr. 1]",
        "    list: Gửi đơn trên cổng nhân sự [tr. 1]",
        "    table: Loại phép | Số ngày [tr. 1]",
        "heading h1: Phép không lương [tr. 2]",  # ngắt trang trong Word → trang 2
        "  para: Tối đa 30 ngày mỗi năm, cần giám đốc duyệt. [tr. 2]",
    ]
    assert tree_of(F.deck_pptx(), "pptx") == [
        "heading h1: An toàn thông tin [tr. 1]", "  list: Khóa máy khi rời chỗ [tr. 1]",
        "heading h1: Mức độ sự cố [tr. 2]", "  table: Mức | Thời hạn [tr. 2]",
    ]
    assert tree_of(F.sheet_xlsx(), "xlsx") == ["heading h1: Bảng lương", "  table: Bậc | Lương cơ bản"]
    md = "# Quy trình\nMở đầu.\n\n## 1. Chuẩn bị\n- Chạy test\n- Kiểm tra gate\n\n| Bước | Lệnh |\n|---|---|\n| 1 | make test |\n\n```\ndeploy --dry-run\n```\n"
    assert tree_of(md.encode(), "md") == [
        "heading h1: Quy trình", "  para: Mở đầu.", "  heading h2: 1. Chuẩn bị", "    list: - Chạy test", "    table: Bước | Lệnh", "    para: ```",
    ]


# ---------- chia đoạn ----------

def _long_section(n: int) -> str:
    return " ".join(f"Sentence number {i} describes one operational rule for the backup team in detail." for i in range(n))


def test_chunker_never_splits_a_table():
    rows = "\n".join(f"| R{i} | value {i} | note {i} |" for i in range(12))
    md = f"# Sizing\n{_long_section(40)}\n\n| Name | Value | Note |\n|---|---|---|\n{rows}\n\n{_long_section(10)}\n"
    chunks = chunk_nodes(nodes_of(md.encode(), "md"))
    with_table = [c for c in chunks if "Name | Value | Note" in c.text]
    assert len(with_table) == 1 and with_table[0].hasTable
    assert all(f"R{i} | value {i}" in with_table[0].text for i in range(12))  # cả bảng trong một đoạn
    assert all(c.tokens <= MAX_TOKENS for c in chunks)


def test_huge_table_splits_by_row_groups_repeating_the_header():
    rows = "\n".join(f"| R{i} | {'x' * 60} |" for i in range(200))
    chunks = chunk_nodes(nodes_of(f"# Sheet\n| Key | Payload |\n|---|---|\n{rows}\n".encode(), "md"))
    parts = [c for c in chunks if c.hasTable]
    assert len(parts) > 1
    assert all(c.text.split("\n\n")[-1].startswith("Key | Payload") for c in parts)  # mỗi phần lặp lại dòng tiêu đề
    body = [ln for c in parts for ln in c.text.split("\n") if ln.startswith("R")]
    assert body == [f"R{i} | {'x' * 60}" for i in range(200)]  # mỗi dòng xuất hiện đúng một lần, đúng thứ tự


def test_chunker_overlap_and_section_boundaries():
    md = f"# A\n{_long_section(60)}\n\n# B\nShort section B stays alone in its own chunk.\n"
    chunks = chunk_nodes(nodes_of(md.encode(), "md"))
    a = [c for c in chunks if c.path == ["A"]]
    assert len(a) >= 3 and [c.path for c in chunks if "section B" in c.text] == [["B"]]
    for prev, nxt in zip(a, a[1:], strict=False):
        head = nxt.text.split("Sentence number")[1:3]
        overlap = "Sentence number" + head[0]
        assert overlap.strip() in prev.text  # đoạn sau mở đầu bằng phần cuối đoạn trước
        assert 0 < tokens(overlap) <= OVERLAP_TOKENS
    assert all(c.tokens <= MAX_TOKENS for c in chunks)


def test_chunk_pages_span_the_idea_across_pages():
    chunks = chunk_nodes(nodes_of(F.policy_pdf(), "pdf"))
    roll = next(c for c in chunks if "Rollback must start" in c.text)
    assert (roll.pageStart, roll.pageEnd) == (1, 2) and roll.section == "mục 2 Rollback policy · tr. 1–2"
    assert "has to record the decision" in roll.text  # câu nối từ trang 2


def test_quote_pages_come_from_the_exact_position():
    c = Chunk("x", [], "first part on page three\n\nsecond part on page four", 3, 4, 10, False, [[0, 3, 3], [26, 4, 4]])
    at = locate_quote("second part on page four", c.text)
    assert at and pages_of(c.text, c.spans, *at) == (4, 4)
    assert pages_of(c.text, c.spans, 0, 40) == (3, 4)


def test_locate_quote_is_exact_after_whitespace_normalisation():
    src = "Rollback phải bắt đầu\ntrong vòng 15 phút  khi bản phát hành lỗi."
    assert locate_quote("Rollback phải bắt đầu trong vòng 15 phút khi bản phát hành lỗi.", src)
    assert locate_quote("“Rollback phải bắt đầu trong vòng 15 phút”", src)  # bỏ ngoặc kép bao ngoài
    assert locate_quote("Rollback phải bắt đầu trong vòng 30 phút", src) is None  # sai một chữ số
    assert locate_quote("bắt đầu trong vòng 15 phút khi bản phát hành bị lỗi", src) is None  # thêm chữ
    assert locate_quote("15 phút", src) is None  # quá ngắn để kiểm


def test_rrf_prefers_hits_found_by_both_searches():
    h = lambda i: Hit(i, "s", "n", "sec", "t", 1, 0)  # noqa: E731
    merged = rrf([[h("a"), h("b"), h("c")], [h("c"), h("d")]], 3)
    assert [x.id for x in merged][0] == "c"


# ---------- đánh giá trích xuất: precision của trích dẫn ----------

EVAL_CHUNKS = [
    "Nhân viên mới phải hoàn thành khóa an toàn thông tin trong 7 ngày đầu. Quản lý trực tiếp theo dõi tiến độ.",
    "Mật khẩu phải dài tối thiểu 12 ký tự và đổi mỗi 90 ngày. Không dùng lại 5 mật khẩu gần nhất.",
    "Sự cố mức P1 phải báo cho trưởng ca trong 15 phút. Sau sự cố, nhóm viết báo cáo trong 2 ngày làm việc.",
]
# (chunk, quote, đúng nguyên văn?) - gồm câu chép đúng, câu diễn đạt lại, câu sai số, câu bịa
EVAL_UNITS = [
    (1, "Nhân viên mới phải hoàn thành khóa an toàn thông tin trong 7 ngày đầu.", True),
    (1, "Quản lý trực tiếp theo dõi tiến độ.", True),
    (2, "Mật khẩu phải dài tối thiểu 12 ký tự và đổi mỗi 90 ngày.", True),
    (2, "Mật khẩu cần dài ít nhất 12 ký tự.", False),
    (3, "Sự cố mức P1 phải báo cho trưởng ca trong 15 phút.", True),
    (3, "Sự cố mức P1 phải báo cho trưởng ca trong 30 phút.", False),
    (3, "Mọi sự cố đều phải họp rút kinh nghiệm với giám đốc.", False),
    (9, "Nhân viên mới phải hoàn thành khóa an toàn thông tin trong 7 ngày đầu.", False),  # đoạn không tồn tại
]


def test_extraction_eval_citation_precision(ctx, monkeypatch):
    monkeypatch.setattr(knowledge, "mock_units", lambda chunks: {"units": [
        {"chunk": c, "kind": "rule", "title": q[:30], "body": q, "quote": q} for c, q, _ in EVAL_UNITS]})
    chunks = [{"id": f"c{i}", "section": "x", "text": x, "spans": [[0, i + 1, i + 1]], "hasTable": False} for i, x in enumerate(EVAL_CHUNKS)]
    with unit_of_work():
        kept, rejected = knowledge._extract({"orgId": ctx.ids.orgId, "id": "s", "version": 1}, chunks)
    correct = {q for _, q, ok in EVAL_UNITS if ok}
    precision = sum(1 for u in kept if u["quote"] in correct and u["quote"] in EVAL_CHUNKS[int(u["chunkId"][1:])]) / len(kept)
    recall = len({u["quote"] for u in kept} & correct) / len(correct)
    assert precision == 1.0 and recall == 1.0
    assert rejected == sum(1 for *_, ok in EVAL_UNITS if not ok)
    assert {u["pageStart"] for u in kept} == {1, 2, 3}


# ---------- qua API: pipeline, OCR, tài liệu dài, thử lại ----------

def _source(ctx, sid: str) -> dict:
    return ctx.author("GET", f"/api/sources/{sid}").body


def _steps(src: dict) -> dict:
    return {s["key"]: s for s in src["steps"]}


def test_pipeline_runs_every_step_and_keeps_verified_units(ctx):
    r = ctx.author.upload("/api/sources", "runbook.pdf", F.policy_pdf(), PDF_MIME)
    assert r.status == 200
    sid = r.body["source"]["id"]
    drain_jobs()
    s = _source(ctx, sid)
    assert s["status"] == "ready" and s["pages"] == 3
    assert {k: v["status"] for k, v in _steps(s).items()} == dict.fromkeys(_steps(s), "done")
    assert s["summary"] and s["keywords"]
    assert any(c["pageStart"] == 1 and c["pageEnd"] == 2 for c in s["chunks"])
    tree = ctx.author("GET", f"/api/sources/{sid}/structure").body["outline"]
    assert "    table: Level | Response time | Owner [tr. 2]" in tree
    units = ctx.author("GET", f"/api/sources/{sid}/units").body
    chunks = {c["id"]: c for c in s["chunks"]}
    assert units and all(u["quote"] in chunks[u["chunkId"]]["text"] for u in units)  # trích dẫn khớp 100%
    rollback = next(u for u in units if "has to record the decision" in u["quote"] or "Rollback must start" in u["quote"])
    assert rollback["pageStart"] in (1, 2) and rollback["pageEnd"] in (1, 2)
    assert ctx.author.upload("/api/sources", "copy.pdf", F.policy_pdf(), PDF_MIME).status == 409  # trùng nội dung
    assert ctx.author("POST", f"/api/sources/{sid}/retry").status == 409  # không có bước lỗi


def test_scanned_pdf_is_read_with_ocr(ctx, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_pdf_page", lambda buf, i: f"BẢN SCAN\nTrang {i + 1} quy định sao lưu dữ liệu hằng ngày lúc 23 giờ.\n")
    r = ctx.author.upload("/api/sources", "scan.pdf", F.scanned_pdf(text_pages=1, image_pages=2), PDF_MIME)
    drain_jobs()
    s = _source(ctx, r.body["source"]["id"])
    assert s["status"] == "ready" and _steps(s)["parse"]["ocrPages"] == 2
    ocr_chunks = [c for c in s["chunks"] if "sao lưu dữ liệu hằng ngày" in c["text"]]
    assert {(c["pageStart"], c["pageEnd"]) for c in ocr_chunks} == {(2, 2), (3, 3)}


def test_scanned_pdf_without_ocr_fails_clearly_then_retry_after_installing(ctx, monkeypatch):
    calls: list[int] = []

    def missing(*_a):  # noqa: ANN202
        raise ocr.OcrUnavailable()
    monkeypatch.setattr(ocr, "available", lambda: False)
    monkeypatch.setattr(ocr, "ocr_pdf_page", missing)
    r = ctx.author.upload("/api/sources", "only-scan.pdf", F.scanned_pdf(text_pages=0, image_pages=3), PDF_MIME)
    sid = r.body["source"]["id"]
    drain_jobs()
    s = _source(ctx, sid)
    assert s["status"] == "failed" and "OCR" in s["error"] and _steps(s)["structure"]["status"] == "failed"
    assert "Tesseract" in _steps(s)["parse"]["warning"]
    # cài OCR xong bấm Thử lại: đọc lại đúng các trang scan rồi chạy tiếp
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "ocr_pdf_page", lambda buf, i: calls.append(i) or f"Quy định kho số {i + 1}: ra vào phải ký sổ bảo vệ.")
    assert ctx.author("POST", f"/api/sources/{sid}/retry").status == 200
    drain_jobs()
    s = _source(ctx, sid)
    assert s["status"] == "ready" and sorted(calls) == [0, 1, 2] and not _steps(s)["parse"].get("warning")
    assert {p for c in s["chunks"] for p in range(c["pageStart"], c["pageEnd"] + 1)} == {1, 2, 3}


def test_300_page_document_is_processed_in_parts_and_retried_from_the_failed_part(ctx, monkeypatch):
    real = P._pdf_page_elements
    seen: list[int] = []
    broken = {"on": True}

    def flaky(page, page_no):  # noqa: ANN001, ANN202
        if broken["on"] and page_no == 140:
            raise RuntimeError("trang hỏng")
        seen.append(page_no)
        return real(page, page_no)
    monkeypatch.setattr(P, "_pdf_page_elements", flaky)
    r = ctx.author.upload("/api/sources", "operations-manual.pdf", F.long_pdf(300), PDF_MIME)
    sid = r.body["source"]["id"]
    drain_jobs()
    s = _source(ctx, sid)
    parse_step = _steps(s)["parse"]
    assert s["status"] == "failed" and parse_step["status"] == "failed" and parse_step["done"] == 125  # 5 phần đầu đã lưu
    before = len(seen)
    broken["on"] = False
    assert ctx.author("POST", f"/api/sources/{sid}/retry").status == 200
    drain_jobs()
    s = _source(ctx, sid)
    assert s["status"] == "ready" and s["pages"] == 300
    assert min(seen[before:]) == 126  # chạy tiếp từ phần lỗi, không đọc lại 125 trang đầu
    assert all(_steps(s)[k]["status"] == "done" for k in ("parse", "structure", "chunk", "index", "enrich", "extract", "map"))
    pages = {p for c in s["chunks"] for p in range(c["pageStart"], c["pageEnd"] + 1)}
    assert pages == set(range(1, 301))
    # trích dẫn đúng trang: đoạn chứa "P237" phải ghi trang 237
    c237 = next(c for c in s["chunks"] if "Page marker P237." in c["text"])
    assert c237["pageStart"] <= 237 <= c237["pageEnd"] and c237["pageStart"] >= 231 and c237["pageEnd"] <= 240  # trong chương 24
    with unit_of_work():
        units = many(select(t.knowledge_units.c.quote, t.knowledge_units.c.pageStart, t.knowledge_units.c.pageEnd).where(t.knowledge_units.c.sourceId == sid))
    import re
    numbered = [(int(m.group(1)), x["pageStart"], x["pageEnd"]) for x in units if (m := re.search(r"checklist item (\d+)\.", x["quote"]))]
    assert len(numbered) >= 30 and all(n == ps == pe for n, ps, pe in numbered)  # đơn vị ghi đúng trang của câu trích


def test_page_limit(ctx, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings(), "SOURCE_MAX_PAGES", 2)
    r = ctx.author.upload("/api/sources", "too-long.pdf", F.long_pdf(3), PDF_MIME)
    drain_jobs()
    s = _source(ctx, r.body["source"]["id"])
    assert s["status"] == "failed" and "tối đa 2 trang" in s["error"]


def test_hybrid_search_finds_exact_codes_and_unaccented_words(ctx):
    doc = ("# Mã lỗi\nLỗi ERR4711 xảy ra khi chứng chỉ hết hạn, gia hạn chứng chỉ rồi chạy lại.\n\n"
           "# Hoàn tiền\nChính sách hoàn tiền áp dụng trong 30 ngày kể từ ngày mua hàng.\n")
    r = ctx.author.upload("/api/sources", "ma-loi.md", doc, MD)
    sid = r.body["source"]["id"]
    drain_jobs()
    with unit_of_work():
        kw = search_by_keywords(ctx.ids.orgId, [sid], "chinh sach hoan tien", 3)
        assert kw and "Chính sách hoàn tiền" in kw[0].text  # gõ không dấu vẫn tìm được
        hits = search_sources(ctx.ids.orgId, [sid], "ERR4711", 2)
        assert "ERR4711" in hits[0].text


def test_duplicates_cluster_and_conflicts_are_resolved(ctx):
    shared = "Mọi nhân viên mới phải tham dự buổi định hướng vào sáng thứ hai đầu tiên."
    a = ctx.author.upload("/api/sources", "so-tay-a.md", f"# Thử việc\nThời gian thử việc của nhân viên văn phòng là 60 ngày kể từ ngày nhận việc. {shared}\n", MD)
    b = ctx.author.upload("/api/sources", "so-tay-b.md", f"# Thử việc\nThời gian thử việc của nhân viên văn phòng là 30 ngày kể từ ngày nhận việc. {shared}\n", MD)
    ids = {a.body["source"]["id"], b.body["source"]["id"]}
    drain_jobs()
    with unit_of_work():
        units = many(select(t.knowledge_units).where(t.knowledge_units.c.sourceId.in_(ids)))
    same = [u for u in units if "buổi định hướng" in u["quote"]]
    assert len(same) == 2 and same[0]["clusterId"] == same[1]["clusterId"]  # một ý, hai nguồn
    mine = [c for c in ctx.author("GET", "/api/sources/conflicts").body if {c["a"]["sourceId"], c["b"]["sourceId"]} == ids]
    assert len(mine) == 1 and "60" in mine[0]["note"] and "30" in mine[0]["note"]
    c = mine[0]
    assert ctx.author("POST", f"/api/sources/conflicts/{c['id']}/resolve", {"choice": "a"}).status == 200
    assert not [x for x in ctx.author("GET", "/api/sources/conflicts").body if x["id"] == c["id"]]
    with unit_of_work():
        loser = scalar(select(t.knowledge_units.c.status).where(t.knowledge_units.c.id == c["b"]["id"]))
    assert loser == "superseded"


def test_new_version_archives_old_units(ctx):
    r = ctx.author.upload("/api/sources", "quy-che.md", "# Quy chế\nNhân viên phải đeo thẻ ra vào trong suốt giờ làm việc tại văn phòng.\n", MD)
    sid = r.body["source"]["id"]
    drain_jobs()
    ctx.author.upload(f"/api/sources?replace={sid}", "quy-che.md", "# Quy chế\nNhân viên phải đeo thẻ ra vào và mặc đồng phục khi tiếp khách tại văn phòng.\n", MD)
    drain_jobs()
    with unit_of_work():
        rows = many(select(t.knowledge_units.c.version, t.knowledge_units.c.status).where(t.knowledge_units.c.sourceId == sid))
        n_old = scalar(select(func.count()).select_from(t.doc_nodes).where(t.doc_nodes.c.sourceId == sid, t.doc_nodes.c.version == 1))
    assert {(x["version"], x["status"]) for x in rows} == {(1, "archived"), (2, "active")}
    assert n_old == 0


@pytest.mark.parametrize(("name", "maker", "mime"), [
    ("chinh-sach.docx", F.policy_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ("an-toan.pptx", F.deck_pptx, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ("luong.xlsx", F.sheet_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
])
def test_office_formats_are_processed(ctx, name, maker, mime):
    r = ctx.author.upload("/api/sources", name, maker(), mime)
    assert r.status == 200, r.body
    drain_jobs()
    s = _source(ctx, r.body["source"]["id"])
    assert s["status"] == "ready" and s["chunks"]


def test_text_elements_keep_vietnamese_lists_and_numbered_headings():
    els = text_elements("1. Chuẩn bị\nChạy test.\n- bước một\n- bước hai\n", None)
    assert [e["k"] for e in els] == ["heading", "para", "list"]
