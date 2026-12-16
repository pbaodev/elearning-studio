"""OCR tại chỗ cho trang scan / ảnh: gọi Tesseract (CLI) từng trang, không gửi ảnh ra ngoài.

Cấu hình (.env): OCR_ENGINE=tesseract | off, OCR_LANG=vie+eng, OCR_DPI=300, TESSERACT_CMD=tesseract.
Máy chưa cài Tesseract thì `available()` là False: trang scan được đánh dấu "chưa đọc được" thay vì làm hỏng cả tài liệu.
Cài trên macOS: brew install tesseract tesseract-lang · Ubuntu: apt install tesseract-ocr tesseract-ocr-vie
"""
import logging
import shutil
import subprocess
import tempfile
from functools import cache
from pathlib import Path

from app.config import settings

log = logging.getLogger("lms.ocr")
OCR_TIMEOUT_SECONDS = 120


class OcrUnavailable(Exception):
    """Trang cần OCR nhưng máy chủ chưa có công cụ OCR"""


@cache
def _cmd() -> str | None:
    if settings().OCR_ENGINE == "off":
        return None
    return shutil.which(settings().TESSERACT_CMD)


def available() -> bool:
    return _cmd() is not None


def ocr_png(png: bytes) -> str:
    """Chữ trong một ảnh PNG/JPG. Không có Tesseract thì báo OcrUnavailable."""
    cmd = _cmd()
    if not cmd:
        raise OcrUnavailable()
    with tempfile.TemporaryDirectory(prefix="lms-ocr-") as d:
        img = Path(d) / "page.png"
        img.write_bytes(png)
        r = subprocess.run([cmd, str(img), "stdout", "-l", settings().OCR_LANG, "--psm", "3"],  # noqa: S603 - lệnh cố định, đường dẫn tạm
                           capture_output=True, timeout=OCR_TIMEOUT_SECONDS, check=False)
    if r.returncode != 0:
        err = r.stderr.decode(errors="replace")[:300]
        log.warning("tesseract lỗi: %s", err)
        raise RuntimeError(f"OCR lỗi: {err}")
    return r.stdout.decode("utf-8", errors="replace")


def ocr_pdf_page(buf: bytes, index: int) -> str:
    """Kết xuất một trang PDF thành ảnh (pypdfium2) rồi OCR"""
    if not available():
        raise OcrUnavailable()
    import io

    import pypdfium2 as pdfium
    pdf = pdfium.PdfDocument(buf)
    try:
        img = pdf[index].render(scale=settings().OCR_DPI / 72).to_pil()
    finally:
        pdf.close()
    out = io.BytesIO()
    img.save(out, format="PNG")
    return ocr_png(out.getvalue())
