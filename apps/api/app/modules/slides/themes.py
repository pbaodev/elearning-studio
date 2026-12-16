"""Theme và brand kit của bộ slide. Giao diện không ghi vào từng slide mà tính lúc hiển thị / xuất,
nên đổi theme hoặc brand kit thì cả bộ slide đổi theo.

- Theme: màu nhấn, bộ font (cùng khóa với giao diện khóa học: classic / modern / clean), màu nền slide.
  Theme dựng sẵn nằm ở đây; công ty tạo thêm theme riêng trong bảng `themes` (id là uuid).
- Brand kit: nhận diện công ty. Có brand kit thì màu nhấn, bộ font của brand kit đè lên theme; thêm logo và chữ chân slide.
"""
import re

from sqlalchemy import select

from app.shared import tables as t
from app.shared.db import one

HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
FONT_KEYS = ("classic", "modern", "clean")
# tiêu đề / nội dung của từng bộ font (giống apps/web/src/theme.jsx); máy không có font thì dùng font dự phòng
FONT_FAMILIES = {
    "classic": ("Lato", "Merriweather"),
    "modern": ("Figtree", "Inter"),
    "clean": ("Inter", "Inter"),
}
SVG_FALLBACK = {"Lato": "Arial, sans-serif", "Figtree": "Arial, sans-serif", "Inter": "Arial, sans-serif", "Merriweather": "Georgia, serif"}

BUILTIN_THEMES: dict[str, dict] = {
    "classic": {"name": "Cổ điển", "tokens": {"accent": "#ff6119", "font": "classic", "bg": "#ffffff"}},
    "ocean": {"name": "Biển", "tokens": {"accent": "#2563eb", "font": "modern", "bg": "#f8fafc"}},
    "forest": {"name": "Rừng", "tokens": {"accent": "#0f9f6e", "font": "clean", "bg": "#ffffff"}},
    "sand": {"name": "Cát", "tokens": {"accent": "#ca8a04", "font": "classic", "bg": "#fffbeb"}},
    "plum": {"name": "Mận", "tokens": {"accent": "#7c3aed", "font": "modern", "bg": "#faf5ff"}},
}
DEFAULT_THEME = "classic"


def clean_tokens(tokens: dict) -> dict:
    """Chỉ giữ token hợp lệ; thiếu thì lấy theo theme mặc định"""
    base = BUILTIN_THEMES[DEFAULT_THEME]["tokens"]
    accent = tokens.get("accent") if isinstance(tokens.get("accent"), str) and HEX.match(tokens["accent"]) else base["accent"]
    font = tokens.get("font") if tokens.get("font") in FONT_KEYS else base["font"]
    bg = tokens.get("bg") if isinstance(tokens.get("bg"), str) and HEX.match(tokens["bg"]) else base["bg"]
    return {"accent": accent.lower(), "font": font, "bg": bg.lower()}


def theme_row(org_id: str, theme_id: str) -> dict | None:
    """Theme theo khóa: dựng sẵn hoặc theme của công ty"""
    if theme_id in BUILTIN_THEMES:
        return {"id": theme_id, "builtin": True, **BUILTIN_THEMES[theme_id]}
    r = one(select(t.themes).where(t.themes.c.id == theme_id, t.themes.c.orgId == org_id))
    return {"id": r["id"], "builtin": False, "name": r["name"], "tokens": clean_tokens(r["tokens"])} if r else None


def brand_kit_row(org_id: str, brand_kit_id: str | None) -> dict | None:
    if not brand_kit_id:
        return None
    return one(select(t.brand_kits).where(t.brand_kits.c.id == brand_kit_id, t.brand_kits.c.orgId == org_id))


def effective_theme(tokens: dict, brand: dict | None) -> dict:
    """Giao diện cuối cùng của bộ slide (hàm thuần): brand kit đè màu nhấn và font của theme, thêm logo, chữ chân slide"""
    tk = clean_tokens(tokens)
    out = {**tk, "logo": None, "footer": ""}
    if brand:
        out |= {"accent": brand["accent"].lower() if HEX.match(brand.get("accent") or "") else tk["accent"],
                "font": brand["font"] if brand.get("font") in FONT_KEYS else tk["font"],
                "logo": brand.get("logo") or None, "footer": brand.get("footer") or ""}
    head, body = FONT_FAMILIES[out["font"]]
    return {**out, "head": head, "body": body}


def resolve_theme(org_id: str, theme_id: str, brand_kit_id: str | None) -> dict:
    row = theme_row(org_id, theme_id) or theme_row(org_id, DEFAULT_THEME)
    return effective_theme(row["tokens"], brand_kit_row(org_id, brand_kit_id))


def svg_family(name: str) -> str:
    """font-family cho SVG: font của theme rồi tới font dự phòng có trên máy chủ"""
    return f"'{name}', {SVG_FALLBACK.get(name, 'Arial, sans-serif')}"
