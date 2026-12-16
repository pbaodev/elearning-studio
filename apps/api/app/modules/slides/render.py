"""Dựng bộ slide thành ảnh và PDF bằng renderer SVG dùng chung với video (media/slide_svg.py), áp theme / brand kit."""
import io

from PIL import Image

from app.adapters.render import svg_to_png
from app.modules.media.slide_assets import picture, slide_pictures
from app.modules.media.slide_svg import slide_svg

PDF_ZOOM = 1.5  # 1920×1080: đủ nét khi in và trình chiếu
PDF_DPI = 144.0  # khổ trang 13,33 × 7,5 in (16:9 như PowerPoint)


def slide_assets(org_id: str, s: dict, theme: dict) -> tuple[str | None, dict[str, str]]:
    """Ảnh minh họa (bìa, slide có ảnh), ảnh nền / ảnh chèn và logo brand kit"""
    pic = picture(org_id, s.get("img") or "desk") if s.get("layout") in ("cover", "image") else None
    pics = slide_pictures(org_id, s)
    logo = picture(org_id, theme.get("logo")) if theme.get("logo") else None
    return pic, {**pics, "logo": logo} if logo else pics


def themed_svg(org_id: str, s: dict, n: int, total: int, theme: dict) -> str:
    pic, pics = slide_assets(org_id, s, theme)
    return slide_svg(s, n, total, pic=pic, pics=pics, theme=theme)


def slide_png(org_id: str, s: dict, n: int, total: int, theme: dict, zoom: float | None = None) -> bytes:
    return svg_to_png(themed_svg(org_id, s, n, total, theme), zoom)


def deck_pdf(org_id: str, slides: list[dict], theme: dict) -> bytes:
    """Mỗi slide một trang ảnh (giống hệt ảnh dựng video); trang PDF đúng tỷ lệ 16:9"""
    pages = [Image.open(io.BytesIO(slide_png(org_id, s, i + 1, len(slides), theme, PDF_ZOOM))).convert("RGB") for i, s in enumerate(slides)]
    if not pages:
        raise ValueError("Bộ slide chưa có slide")
    out = io.BytesIO()
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=PDF_DPI)
    return out.getvalue()
