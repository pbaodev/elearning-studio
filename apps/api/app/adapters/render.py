"""SVG → PNG (resvg)."""
import resvg_py


def svg_to_png(svg: str, zoom: float | None = None) -> bytes:
    """zoom: phóng to khi cần ảnh nét hơn (PDF in ra); mặc định đúng kích thước SVG"""
    return bytes(resvg_py.svg_to_bytes(svg_string=svg, font_family="Arial", zoom=zoom) if zoom else resvg_py.svg_to_bytes(svg_string=svg, font_family="Arial"))
