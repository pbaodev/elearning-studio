"""Bộ tài liệu mẫu cố định cho test Document Understanding, tạo bằng code để không phải lưu tệp nhị phân trong repo.

PDF viết tay (font chuẩn Helvetica, chữ ASCII) để điều khiển đúng cỡ chữ, chữ đậm, bảng có kẻ ô, trang chỉ có hình (scan).
"""
import io

PAGE_W, PAGE_H = 595, 842
LEFT = 56
BODY = 11
LINE = 15


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class Page:
    """Vẽ một trang từ trên xuống: tiêu đề, đoạn (nhiều dòng), bảng kẻ ô, hình chữ nhật (giả ảnh scan)"""

    def __init__(self) -> None:
        self.ops: list[str] = []
        self.y = 60.0

    def _text(self, x: float, top: float, size: float, s: str, bold: bool = False) -> None:
        self.ops.append(f"BT /F{2 if bold else 1} {size} Tf {x:.1f} {PAGE_H - top - size:.1f} Td ({_esc(s)}) Tj ET")

    def heading(self, s: str, level: int = 1) -> "Page":
        size = {1: 18, 2: 14}.get(level, 12)
        self.y += 8
        self._text(LEFT, self.y, size, s, bold=True)
        self.y += size + 10
        return self

    def para(self, *lines: str) -> "Page":
        for ln in lines:
            self._text(LEFT, self.y, BODY, ln)
            self.y += LINE
        self.y += 12
        return self

    def table(self, rows: list[list[str]], col: float = 150, row_h: float = 20) -> "Page":
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                x, top = LEFT + c * col, self.y + r * row_h
                self.ops.append(f"0.5 w {x:.1f} {PAGE_H - top - row_h:.1f} {col:.1f} {row_h:.1f} re S")
                self._text(x + 4, top + 5, 10, cell)
        self.y += len(rows) * row_h + 16
        return self

    def picture(self) -> "Page":
        self.ops.append(f"0.6 g {LEFT} 200 400 400 re f 0 g")
        return self

    def page_number(self, n: int) -> "Page":
        self._text(PAGE_W / 2, PAGE_H - 40, 9, str(n))
        return self


def make_pdf(pages: list[Page]) -> bytes:
    objs: list[bytes] = [b"", b"",
                         b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                         b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for p in pages:
        stream = "\n".join(p.ops).encode("latin-1")
        objs.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        content_no = len(objs)
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>"
                    % (PAGE_W, PAGE_H, content_no))
        kids.append(len(objs))
    objs[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (i + 1, body))
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return out.getvalue()


TABLE = [["Level", "Response time", "Owner"], ["P1", "15 minutes", "On-call engineer"], ["P2", "4 hours", "Team lead"]]


def policy_pdf() -> bytes:
    """3 trang: đoạn văn kéo sang trang sau (tr. 1–2), bảng ở trang 2, mục con, số trang ở chân trang"""
    p1 = (Page().heading("1. Introduction").para("This runbook explains how the platform team handles incidents.", "Every engineer on call must read it once.")
          .heading("2. Rollback policy").para("Rollback must start within 15 minutes when a release breaks checkout or login", "and the on-call engineer")
          .page_number(1))
    p2 = (Page().para("has to record the decision in the incident log before closing the ticket.")
          .heading("2.1 Response levels", 2).table(TABLE).para("Escalate to the team lead when P1 lasts longer than one hour.").page_number(2))
    p3 = Page().heading("3. Contacts").para("Call the duty phone first, then post in the incident channel.").page_number(3)
    return make_pdf([p1, p2, p3])


def scanned_pdf(text_pages: int = 1, image_pages: int = 1) -> bytes:
    pages = [Page().heading(f"Section {i + 1}").para(f"Typed text on page {i + 1} explains the backup rotation rules.") for i in range(text_pages)]
    return make_pdf(pages + [Page().picture() for _ in range(image_pages)])


def long_pdf(n: int = 300) -> bytes:
    """Tài liệu dài: mỗi 10 trang một chương, mỗi trang một đoạn có mã trang riêng để kiểm tra trang trích dẫn"""
    pages = []
    for i in range(n):
        p = Page()
        if i % 10 == 0:
            p.heading(f"{i // 10 + 1}. Chapter {i // 10 + 1}")
        p.para(f"Page marker P{i + 1:03d}. Operators keep the service healthy by following checklist item {i + 1}.",
               "Each step is reviewed during the weekly operations meeting.")
        pages.append(p.page_number(i + 1))
    return make_pdf(pages)


def policy_docx() -> bytes:
    from docx import Document
    from docx.enum.text import WD_BREAK
    d = Document()
    d.add_heading("Quy định nghỉ phép", level=1)
    d.add_paragraph("Nhân viên chính thức có 12 ngày phép năm.")
    d.add_heading("Cách đăng ký", level=2)
    d.add_paragraph("Gửi đơn trên cổng nhân sự", style="List Bullet")
    d.add_paragraph("Quản lý duyệt trong 2 ngày", style="List Bullet")
    t = d.add_table(rows=2, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Loại phép", "Số ngày"
    t.rows[1].cells[0].text, t.rows[1].cells[1].text = "Phép năm", "12"
    d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    d.add_heading("Phép không lương", level=1)
    d.add_paragraph("Tối đa 30 ngày mỗi năm, cần giám đốc duyệt.")
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def deck_pptx() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "An toàn thông tin"
    body = s1.placeholders[1].text_frame
    body.text = "Khóa máy khi rời chỗ"
    body.add_paragraph().text = "Không chia sẻ mật khẩu"
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "Mức độ sự cố"
    tbl = s2.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(6), Inches(1)).table
    for (r, c), v in {(0, 0): "Mức", (0, 1): "Thời hạn", (1, 0): "P1", (1, 1): "15 phút"}.items():
        tbl.cell(r, c).text = v
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def sheet_xlsx() -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Bảng lương"
    for row in [["Bậc", "Lương cơ bản"], ["1", "8000000"], ["2", "10000000"]]:
        ws.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
