"""Đọc tài liệu nguồn thành các phần tử có trang: tiêu đề, đoạn, danh sách, bảng.

Phần tử là dict gọn (lưu thẳng vào doc_pages.elements):
  {"k": "heading" | "para" | "list" | "table", "t": chữ, "lv": cấp tiêu đề, "rows": [[ô]] (bảng), "ps"/"pe": trang đầu/cuối}
PDF và PPTX đọc từng trang (mỗi slide là một trang) để xử lý tài liệu dài theo từng phần và thử lại tiếp từ trang lỗi.
Trang PDF không có lớp chữ (bản scan) thì OCR tại chỗ; máy chưa có OCR thì trang được đánh dấu cần OCR.
"""
import io
import re
import statistics
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field

from app.adapters import ocr
from app.adapters.extract import IMAGES, PAGED, heading_level

MIN_PAGE_TEXT = 20  # trang PDF ít chữ hơn thế mà không có bảng: coi là ảnh scan
MAX_SHEET_ROWS = 5000
BULLET = re.compile(r"^\s*([-*•▪◦–]|\d{1,2}[.)]|[a-z][.)])\s+")
PAGE_NO = re.compile(r"^(trang\s*)?\d{1,4}(\s*/\s*\d{1,4})?$", re.I)
MD_TABLE_SEP = re.compile(r"^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?$")
HEADING_SIZE_RATIO = (1.6, 1.3, 1.15)  # cỡ chữ so với chữ thân → tiêu đề cấp 1, 2, 3


@dataclass(frozen=True)
class PageResult:
    page: int  # số trang (1…); 0 = tài liệu không chia trang, đọc một lần
    elements: list[dict] = field(default_factory=list)
    ocr: bool = False
    needs_ocr: bool = False  # trang ảnh nhưng máy chủ chưa có OCR


def table_text(rows: list[list[str]]) -> str:
    return "\n".join(" | ".join(c for c in r) for r in rows)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def _table(rows: list[list[str]], ps: int | None, pe: int | None = None) -> dict | None:
    rows = [[_nfc(re.sub(r"\s+", " ", c or "").strip()) for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return None
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    return {"k": "table", "t": table_text(rows), "rows": rows, "ps": ps, "pe": pe or ps}


def _el(kind: str, text_: str, ps: int | None, pe: int | None = None, lv: int = 0) -> dict:
    return {"k": kind, "t": _nfc(text_.strip()), **({"lv": lv} if kind == "heading" else {}), "ps": ps, "pe": pe or ps}


def page_count(buf: bytes, kind: str) -> int:
    if kind == "pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(buf)
        try:
            return len(pdf)
        finally:
            pdf.close()
    if kind == "pptx":
        from pptx import Presentation
        return len(Presentation(io.BytesIO(buf)).slides)
    return 1


def parse(buf: bytes, kind: str, start: int = 0, end: int | None = None) -> Iterator[PageResult]:
    """Đọc trang [start, end) (đếm từ 0) với PDF/PPTX; loại khác trả một PageResult(page=0) cho cả tệp"""
    if kind == "pdf":
        yield from _pdf(buf, start, end)
    elif kind == "pptx":
        yield from _pptx(buf, start, end)
    elif kind in IMAGES:
        yield _image(buf)
    elif kind == "docx":
        yield PageResult(0, _docx(buf))
    elif kind == "xlsx":
        yield PageResult(0, _xlsx(buf))
    else:
        yield PageResult(0, text_elements(buf.decode("utf-8", errors="replace"), None, markdown=kind == "md"))


def is_paged(kind: str) -> bool:
    return kind in PAGED


# ---------- văn bản thuần, Markdown, chữ OCR ----------

def _md_row(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def text_elements(text_: str, page: int | None, markdown: bool = False) -> list[dict]:
    """Chia văn bản thành tiêu đề / đoạn / danh sách / bảng (bảng Markdown "| a | b |")"""
    out: list[dict] = []
    para: list[str] = []
    items: list[str] = []
    rows: list[list[str]] = []
    fence: list[str] | None = None

    def flush() -> None:
        if para:
            out.append(_el("para", " ".join(para), page))
            para.clear()
        if items:
            out.append(_el("list", "\n".join(items), page))
            items.clear()
        if rows:
            t = _table(rows, page)
            if t:
                out.append(t)
            rows.clear()

    for raw in text_.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if line.strip().startswith("```"):
            if fence is None:
                flush()
                fence = [line]
            else:
                out.append(_el("para", "\n".join([*fence, line]), page))
                fence = None
            continue
        if fence is not None:
            fence.append(line)
            continue
        s = line.strip()
        if not s:
            flush()
            continue
        if markdown and s.startswith("|"):
            if para or items:
                flush()
            if not MD_TABLE_SEP.match(s):
                rows.append(_md_row(s))
            continue
        if rows:
            flush()
        h = heading_level(s, markdown)
        if h:
            flush()
            out.append(_el("heading", h[1], page, lv=h[0]))
            continue
        if BULLET.match(s):
            if para:
                flush()
            items.append(s)
            continue
        if items:
            flush()
        para.append(s)
    if fence:
        out.append(_el("para", "\n".join(fence), page))
    flush()
    return [e for e in out if e["t"]]


def _image(buf: bytes) -> PageResult:
    try:
        return PageResult(1, text_elements(ocr.ocr_png(buf), 1), ocr=True)
    except ocr.OcrUnavailable:
        return PageResult(1, [], needs_ocr=True)


# ---------- PDF ----------

def _inside(line: dict, boxes: list[tuple]) -> bool:
    cx, cy = (line["x0"] + line["x1"]) / 2, (line["top"] + line["bottom"]) / 2
    return any(b[0] - 1 <= cx <= b[2] + 1 and b[1] - 1 <= cy <= b[3] + 1 for b in boxes)


def _line_size(line: dict) -> float:
    sizes = [c.get("size") or 0 for c in line.get("chars") or [] if c.get("text", "").strip()]
    return max(sizes) if sizes else 0


def _is_bold(line: dict) -> bool:
    chars = [c for c in line.get("chars") or [] if c.get("text", "").strip()]
    return bool(chars) and all("bold" in (c.get("fontname") or "").lower() for c in chars)


def _pdf_heading(line: dict, body: float) -> int | None:
    s = line["text"].strip()
    if len(s) > 110 or s.endswith((".", ",", ";")) or len(s) < 2:
        return None
    size = _line_size(line)
    bigger = next((i + 1 for i, r in enumerate(HEADING_SIZE_RATIO) if body and size >= body * r), None)
    h = heading_level(s)
    if bigger:
        return min(bigger, h[0]) if h else bigger
    if _is_bold(line) and h:
        return h[0]
    if h and h[0] == 1 and s.isupper():
        return 1
    return None


def _pdf_page_elements(page, page_no: int) -> list[dict]:  # noqa: ANN001 - pdfplumber.Page
    tables = [t for t in page.find_tables() if len(t.rows) >= 2]
    boxes = [t.bbox for t in tables]
    placed: list[tuple[float, dict]] = []
    for t in tables:
        el = _table(t.extract(), page_no)
        if el and len(el["rows"][0]) >= 2:
            placed.append((t.bbox[1], el))
    lines = [ln for ln in page.extract_text_lines(strip=True, return_chars=True) if ln["text"].strip() and not _inside(ln, boxes)]
    lines = [ln for ln in lines if not PAGE_NO.match(ln["text"].strip())]
    sizes = [c["size"] for ln in lines for c in ln["chars"] if c.get("text", "").strip()]
    body = statistics.median(sizes) if sizes else 0
    cur: list[str] = []
    cur_kind, cur_top, prev = "para", 0.0, None

    def flush() -> None:
        if cur:
            joined = "\n".join(cur) if cur_kind == "list" else re.sub(r"-\s(?=[a-zà-ỹđ])", "", " ".join(cur))
            placed.append((cur_top, _el(cur_kind, joined, page_no)))
            cur.clear()

    for ln in lines:
        s = ln["text"].strip()
        lv = _pdf_heading(ln, body)
        if lv:
            flush()
            placed.append((ln["top"], _el("heading", s, page_no, lv=lv)))
            prev = None
            continue
        height = max(1.0, ln["bottom"] - ln["top"])
        gap = ln["top"] - prev["bottom"] if prev else 0
        bullet = bool(BULLET.match(s))
        new_block = prev is None or gap > height * 0.8 or (bullet and cur_kind != "list") or (cur_kind == "list" and not bullet and gap > height * 0.3)
        if new_block:
            flush()
            cur_kind, cur_top = ("list" if bullet else "para"), ln["top"]
        elif cur_kind == "list" and not bullet and cur:
            cur[-1] = f"{cur[-1]} {s}"  # dòng tiếp của một mục danh sách
            prev = ln
            continue
        cur.append(s)
        prev = ln
    flush()
    return [e for _, e in sorted(placed, key=lambda x: x[0]) if e["t"]]


def _pdf(buf: bytes, start: int, end: int | None) -> Iterator[PageResult]:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(buf)) as pdf:
        stop = len(pdf.pages) if end is None else min(end, len(pdf.pages))
        for i in range(start, stop):
            page = pdf.pages[i]
            els = _pdf_page_elements(page, i + 1)
            page.flush_cache()
            if sum(len(e["t"]) for e in els) >= MIN_PAGE_TEXT or any(e["k"] == "table" for e in els):
                yield PageResult(i + 1, els)
                continue
            try:
                yield PageResult(i + 1, text_elements(ocr.ocr_pdf_page(buf, i), i + 1), ocr=True)
            except ocr.OcrUnavailable:
                yield PageResult(i + 1, els, needs_ocr=True)


# ---------- PPTX: mỗi slide là một trang ----------

def _shapes(shapes) -> Iterator:  # noqa: ANN001 - python-pptx shapes
    for sh in sorted(shapes, key=lambda s: ((s.top or 0), (s.left or 0))):
        if sh.shape_type == 6:  # nhóm hình
            yield from _shapes(sh.shapes)
        else:
            yield sh


def _slide_elements(slide, no: int) -> list[dict]:  # noqa: ANN001 - python-pptx slide
    title = slide.shapes.title
    title_text = title.text_frame.text.strip() if title is not None and title.has_text_frame else ""
    els = [_el("heading", title_text or f"Slide {no}", no, lv=1)]
    for sh in _shapes(slide.shapes):
        if title is not None and sh.shape_id == title.shape_id:
            continue
        if getattr(sh, "has_table", False) and sh.has_table:
            t = _table([[c.text for c in r.cells] for r in sh.table.rows], no)
            if t:
                els.append(t)
        elif sh.has_text_frame:
            lines = [p.text.strip() for p in sh.text_frame.paragraphs if p.text.strip()]
            if lines:
                els.append(_el("list" if len(lines) > 1 else "para", "\n".join(lines), no))
    if slide.has_notes_slide:
        notes = slide.notes_slide.notes_text_frame.text.strip() if slide.notes_slide.notes_text_frame else ""
        if notes:
            els.append(_el("para", f"Ghi chú: {notes}", no))
    return els


def _pptx(buf: bytes, start: int, end: int | None) -> Iterator[PageResult]:
    from pptx import Presentation
    slides = list(Presentation(io.BytesIO(buf)).slides)
    for i in range(start, len(slides) if end is None else min(end, len(slides))):
        yield PageResult(i + 1, _slide_elements(slides[i], i + 1))


# ---------- DOCX: kiểu Heading N, bảng, ngắt trang Word đã ghi ----------

DOCX_HEADING = re.compile(r"(heading|tiêu đề|title|überschrift|titre)\s*(\d)?", re.I)
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _docx_breaks(p_el) -> int:  # noqa: ANN001 - lxml element
    renders = len(p_el.findall(f".//{W}lastRenderedPageBreak"))
    hard = len([b for b in p_el.findall(f".//{W}br") if b.get(f"{W}type") == "page"])
    return renders + hard


def _docx_style(p) -> tuple[str, int]:  # noqa: ANN001 - docx Paragraph
    name = (p.style.name if p.style is not None else "") or ""
    m = DOCX_HEADING.match(name)
    if m:
        return "heading", int(m.group(2) or 1)
    if "list" in name.lower() or p._p.pPr is not None and p._p.pPr.numPr is not None:
        return "list", 0
    return "para", 0


def _docx(buf: bytes) -> list[dict]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = Document(io.BytesIO(buf))
    out: list[dict] = []
    page, saw_break = 1, False
    for child in d.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "tbl":
            t = _table([[c.text for c in r.cells] for r in Table(child, d).rows], page)
            if t:
                out.append(t)
            continue
        if tag != "p":
            continue
        p = Paragraph(child, d)
        n = _docx_breaks(child)
        start, page = page, page + n
        saw_break = saw_break or n > 0
        s = p.text.strip()
        if not s:
            continue
        kind, lv = _docx_style(p)
        if kind == "para" and p.runs and all(r.bold for r in p.runs if r.text.strip()):
            h = heading_level(s)
            kind, lv = ("heading", h[0]) if h else (kind, lv)
        if kind == "list" and out and out[-1]["k"] == "list" and out[-1]["pe"] == start:
            out[-1] = {**out[-1], "t": f"{out[-1]['t']}\n{s}", "pe": page}
            continue
        out.append(_el(kind, s, start, page, lv=lv))
    if not saw_break:
        out = [{**e, "ps": None, "pe": None} for e in out]
    return out


# ---------- XLSX: mỗi trang tính là một mục, một bảng ----------

def _xlsx(buf: bytes) -> list[dict]:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(buf), read_only=True, data_only=True)
    out: list[dict] = []
    try:
        for ws in wb.worksheets:
            rows = []
            for r in ws.iter_rows(values_only=True):
                cells = ["" if v is None else str(v) for v in r]
                if any(c.strip() for c in cells):
                    rows.append(cells)
                if len(rows) >= MAX_SHEET_ROWS:
                    break
            t = _table(rows, None)
            if not t:
                continue
            last = max(max((i for i, c in enumerate(r) if c), default=0) for r in t["rows"]) + 1
            rows = [r[:last] for r in t["rows"]]
            out += [_el("heading", ws.title, None, lv=1), {**t, "rows": rows, "t": table_text(rows), "sheet": ws.title}]
    finally:
        wb.close()
    return out
