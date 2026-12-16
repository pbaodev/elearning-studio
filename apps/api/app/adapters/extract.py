"""Loại tệp nguồn được nhận và cách nhận diện tiêu đề trong văn bản thuần (dùng chung cho TXT/MD và chữ OCR)."""
import re

from app.shared.errors import bad_request

ACCEPTED = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
    "text/plain": "txt",
    "text/markdown": "md",
    "image/png": "png",
    "image/jpeg": "jpg",
}
KINDS = ("pdf", "docx", "pptx", "xlsx", "txt", "md", "png", "jpg")
ALIASES = {"jpeg": "jpg", "markdown": "md"}
# tệp có trang thật (đọc từng trang, thử lại tiếp từ trang chưa xong); loại khác đọc một lần
PAGED = ("pdf", "pptx")
IMAGES = ("png", "jpg")

NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)[.)]?\s+([A-ZÀ-Ỹa-zà-ỹĐđ].{1,100})$")
CAPS = re.compile(r"^[A-ZÀ-ỸĐ][A-ZÀ-ỸĐ0-9\s,:–-]{4,60}$")
MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
MAX_HEADING_CHARS = 110


def kind_of(filename: str, mime: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    ext = ALIASES.get(ext, ext)
    if ext in KINDS:
        return ext
    k = ACCEPTED.get(mime)
    if not k:
        raise bad_request("Chỉ nhận tệp PDF, DOCX, PPTX, XLSX, TXT, MD hoặc ảnh PNG/JPG", "unsupported_file")
    return k


def heading_level(line: str, markdown: bool = False) -> tuple[int, str] | None:
    """Dòng là tiêu đề thì trả (cấp, chữ tiêu đề). "## X" → 2, "2.1 X" → 2, "QUY ĐỊNH CHUNG" → 1.
    Markdown đã có cú pháp tiêu đề riêng nên chỉ nhận "#"; dòng "1. ..." trong Markdown là danh sách."""
    s = line.strip()
    if not s or len(s) > MAX_HEADING_CHARS:
        return None
    md = MD_HEADING.match(s)
    if md:
        return len(md.group(1)), md.group(2).strip()
    if markdown:
        return None
    num = NUMBERED.match(s)
    if num and not s.endswith((".", ",", ";", ":")) and len(s.split()) <= 14:
        return min(6, num.group(1).count(".") + 1), s
    if CAPS.match(s) and len(s.split()) <= 10:
        return 1, s
    return None
