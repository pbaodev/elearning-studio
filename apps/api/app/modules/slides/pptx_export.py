"""Xuất bộ slide ra PPTX có chữ thật (sửa được trong PowerPoint / Keynote) theo đúng bố cục của renderer SVG.

Layout chuẩn (cover, bullets, steps, two, table, stat, quote, image) và phần tử tự do (hộp chữ, ảnh, hình khối) thành
hộp chữ, bảng, ảnh, hình của PowerPoint; ghi chú người trình bày vào Notes. Slide quá phức tạp (layout lạ, quá nhiều
phần tử) xuất thành ảnh cả slide kèm cảnh báo (Q9)."""
import io
import math

from pptx import Presentation

from app.modules.media.slide_assets import picture_bytes
from app.modules.media.slide_svg import FONT_STACK, PX, H, W, color, num0
from app.modules.slides import pptx_shapes as P
from app.modules.slides.pptx_shapes import Style
from app.modules.slides.render import slide_png

NATIVE_LAYOUTS = ("cover", "bullets", "steps", "two", "table", "stat", "quote", "image")
MAX_ELEMENTS = 20  # nhiều phần tử tự do hơn thì xuất ảnh cả slide
MAX_ITEMS, MAX_TABLE_ROWS, MAX_STATS = 8, 12, 4
BLANK_LAYOUT = 6
INK, MUTED, LIGHT = "#111111", "#555555", "#f8fafc"
TONE = {"light": ("#ffffff", 0.78), "dark": ("#0f172a", 0.6)}
# tên font đầu tiên của mỗi bộ font chọn trên slide (slideModel.js)
FONT_NAME = {k: v.split(",")[0].strip().strip("'") for k, v in FONT_STACK.items()}


def slide_mode(s: dict) -> tuple[str, str | None]:
    """native: dựng bằng hình của PowerPoint; image: ảnh cả slide (kèm lý do)"""
    if s.get("layout") not in NATIVE_LAYOUTS:
        return "image", f'bố cục "{s.get("layout")}" chưa có trong PowerPoint'
    if len(s.get("boxes") or []) > MAX_ELEMENTS:
        return "image", f"có hơn {MAX_ELEMENTS} phần tử đặt tự do"
    return "native", None


def pptx_warnings(slides: list[dict], theme: dict) -> list[str]:
    """Cảnh báo trước khi tải (hàm thuần): slide xuất thành ảnh, font cần cài trên máy mở tệp"""
    out = [f"Slide {i + 1} xuất thành ảnh vì {why}, không sửa chữ được" for i, s in enumerate(slides) for mode, why in [slide_mode(s)] if mode == "image"]
    fonts = sorted({theme["head"], theme["body"], *(FONT_NAME[s["font"]] for s in slides if s.get("font") in FONT_NAME)}
                   | {FONT_NAME[b["font"]] for s in slides for b in s.get("boxes") or [] if isinstance(b, dict) and b.get("font") in FONT_NAME})
    out.append(f"PowerPoint dùng font {', '.join(fonts)}; máy chưa cài font này sẽ thay bằng font gần nhất")
    if any(s.get("st") for s in slides):
        out.append("Vị trí và cỡ chữ người soạn chỉnh tay được giữ gần đúng")
    return out


class _Deck:
    """Ngữ cảnh dựng một bộ slide: theme, ảnh đã tải, cách đổi màu chữ trên nền tối"""

    def __init__(self, org_id: str, theme: dict, total: int) -> None:
        self.org_id, self.theme, self.total = org_id, theme, total
        self.accent = theme["accent"]
        self.logo = picture_bytes(org_id, theme["logo"]) if theme.get("logo") else None

    def image(self, img: object) -> bytes | None:
        r = picture_bytes(self.org_id, img)
        return r[1] if r else None

    def part(self, base: Style, st: dict | None, dark: bool = False) -> tuple[Style, float, float]:
        """Định dạng người soạn đặt cho một phần (st[phần]): màu, đậm, nghiêng, gạch chân, font, cỡ; trả cả độ dời (px)"""
        s = base.but(color=LIGHT if dark and base.color in (INK, "#262626") else "#cbd5e1" if dark and base.color == MUTED else base.color)
        if not st:
            return s, 0, 0
        k = num0(st.get("size")) or 1
        s = s.but(size=s.size * k, color=color(st.get("color")) or s.color, italic=bool(st.get("i")), underline=bool(st.get("u")),
                  bold=st["b"] if isinstance(st.get("b"), bool) else s.bold, font=FONT_NAME.get(st.get("font")) or s.font, align=st.get("align") or s.align)
        return s, num0(st.get("x")) / 100 * W, num0(st.get("y")) / 100 * H


def _head_font(d: _Deck, s: dict) -> str:
    return FONT_NAME.get(s.get("font")) or d.theme["head"]


def _body_font(d: _Deck, s: dict) -> str:
    return FONT_NAME.get(s.get("font")) or d.theme["body"]


def _cover(sl, d: _Deck, s: dict) -> None:  # noqa: ANN001
    st = s.get("st") or {}
    pic = None if color(s.get("bg")) else d.image(s.get("img") or "desk")
    if pic:
        P.picture(sl, pic, 0, 0, W, H)
        P.rect(sl, 0, 0, W, H, "#0f172a", opacity=0.7)
    else:
        P.rect(sl, 0, 0, W, H, color(s.get("bg")) or "#1e293b")
    head = _head_font(d, s)
    if s.get("kicker"):
        k, dx, dy = d.part(Style(18, "#e2e8f0", head, bold=True, upper=True), st.get("kicker"))
        P.text_box(sl, 90 + dx, 210 + dy, 1000, 34, [s["kicker"]], k)
    title, dx, dy = d.part(Style(64, "#ffffff", head, bold=True), st.get("title"))
    P.text_box(sl, 90 + dx, 245 + dy, 1050, 240, [s.get("title") or ""], title)
    if s.get("sub"):
        sub, dx, dy = d.part(Style(30, "#e2e8f0", _body_font(d, s)), st.get("sub"))
        P.text_box(sl, 90 + dx, 490 + dy, 1050, 90, [s["sub"]], sub)
    P.rect(sl, 90, 600, 86, 7, d.accent)


def _backdrop(sl, d: _Deck, s: dict) -> bool:  # noqa: ANN001
    """Nền slide thường: màu theme / màu slide, ảnh nền có lớp phủ; trả về True nếu phủ tối (chữ sáng)"""
    P.rect(sl, 0, 0, W, H, color(s.get("bg")) or d.theme["bg"])
    pic = d.image(s["bgImg"]) if s.get("bgImg") else None
    tone = s.get("bgTone") or "light"
    if pic:
        P.picture(sl, pic, 0, 0, W, H)
        if tone in TONE:
            P.rect(sl, 0, 0, W, H, TONE[tone][0], opacity=TONE[tone][1])
    P.rect(sl, 0, 0, 11, H, d.accent)
    return bool(pic) and tone == "dark"


def _items(s: dict) -> list[str]:
    return [str(x) for x in s.get("items") or [] if x][:MAX_ITEMS]


def _body(sl, d: _Deck, s: dict, dark: bool) -> None:  # noqa: ANN001
    st = (s.get("st") or {}).get("body")
    layout, body = s.get("layout"), _body_font(d, s)
    base, dx, dy = d.part(Style(30, INK, body), st, dark)
    x0, y0 = 80 + dx, 230 + dy
    if layout in ("bullets", "steps"):
        P.text_box(sl, x0, y0, 1120, 400, _items(s), base, bullet="number" if layout == "steps" else "dot", bullet_color=d.accent, gap=26)
    elif layout == "image":
        P.text_box(sl, x0, y0, 580, 400, _items(s), base.but(size=base.size * 28 / 30), bullet="dot", bullet_color=d.accent, gap=24)
        pic = d.image(s.get("img") or "desk")
        if pic:
            P.picture(sl, pic, 700 + dx, 220 + dy, 500, 340)
    elif layout == "two":
        plain, _, _ = d.part(Style(26, INK, body), st)  # cột có nền sáng riêng: chữ giữ màu tối
        for i, c in enumerate((s.get("cols") or [])[:2]):
            cx = x0 + i * 570
            P.rect(sl, cx, y0, 540, 400, "#f4f4f5", shape="round")
            P.text_box(sl, cx + 30, y0 + 30, 480, 50, [c[0] if c else ""], plain.but(size=plain.size * 32 / 26, bold=True, font=_head_font(d, s)))
            P.text_box(sl, cx + 30, y0 + 95, 480, 290, [str(v) for v in c[1:] if v], plain, bullet="dot", bullet_color=d.accent, gap=14)
    elif layout == "table":
        _table(sl, d, s, base, x0, y0)
    elif layout == "stat":
        for i, v in enumerate((s.get("stats") or [])[:MAX_STATS]):
            n = len((s.get("stats") or [])[:MAX_STATS])
            cw = (W - 160) / max(n, 1)
            P.text_box(sl, x0 + 20 + i * cw, y0 + 70, cw - 40, 110, [v[0] if v else ""], base.but(size=base.size * 80 / 30, bold=True, color=d.accent, font=_head_font(d, s)))
            P.text_box(sl, x0 + 20 + i * cw, y0 + 190, cw - 40, 90, [v[1] if len(v) > 1 else ""], base.but(size=base.size * 24 / 30))
    elif layout == "quote":
        P.text_box(sl, 120 + dx, y0 + 20, 1040, 260, [f"“{s.get('quote') or ''}”"], base.but(size=base.size * 40 / 30, italic=True))
        P.text_box(sl, 120 + dx, y0 + 300, 1040, 40, [f"— {s.get('by') or ''}"], base.but(size=base.size * 26 / 30, color=LIGHT if dark else MUTED))


def _table(sl, d: _Deck, s: dict, base: Style, x0: float, y0: float) -> None:  # noqa: ANN001
    head = [str(x) for x in s.get("head") or []]
    rows = [[str(c) for c in r] for r in (s.get("rows") or [])[:MAX_TABLE_ROWS]]
    if not head:
        return
    row_h = min(56, 420 / (len(rows) + 1))
    tbl = sl.shapes.add_table(len(rows) + 1, len(head), P.px(x0), P.px(y0), P.px(W - 160), P.px(row_h * (len(rows) + 1))).table
    cell_style = base.but(size=base.size * 22 / 30, color=INK)
    for r, values in enumerate([head, *rows]):
        for c in range(len(head)):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = P.rgb(d.accent if r == 0 else "#ffffff" if r % 2 else "#fafafa")
            tf = cell.text_frame
            tf.paragraphs[0].text = ""
            run = tf.paragraphs[0].add_run()
            run.text = values[c] if c < len(values) else ""
            P._run_style(run, cell_style.but(color="#ffffff", bold=True, font=_head_font(d, s)) if r == 0 else cell_style.but(bold=c == 0))


def _element(sl, d: _Deck, b: dict) -> None:  # noqa: ANN001
    """Phần tử tự do: tọa độ % khung như trên web; cỡ chữ hộp chữ = 22 px web × hệ số"""
    x, y, w = num0(b.get("x")) / 100 * W, num0(b.get("y")) / 100 * H, num0(b.get("w")) / 100 * W
    h = (num0(b.get("h")) or 20) / 100 * H
    op = num0(b.get("op")) or 1
    kind = b.get("kind") or "text"
    shape = None
    if kind == "img":
        pic = d.image(b.get("img") or "desk")
        shape = P.picture(sl, pic, x, y, w, h) if pic else None
    elif kind == "shape" and b.get("shape") in ("line", "arrow"):
        c = color(b.get("stroke")) or color(b.get("fill")) or "#111827"
        shape = P.line(sl, x, y + 14 * PX, x + w, y + 14 * PX, c, max(1, num0(b.get("sw")) or 3) * PX, b.get("shape") == "arrow")
    elif kind == "shape":
        stroke = color(b.get("stroke"))
        shape = P.rect(sl, x, y, w, h, color(b.get("fill")), stroke=stroke, sw=max(1, num0(b.get("sw")) or 3) * PX, shape=b.get("shape") or "rect", opacity=op)
    else:
        size = 22 * (num0(b.get("size")) or 1) * PX
        lines = str(b.get("text") or "").split("\n")
        fill = color(b.get("fill"))
        st = Style(size, color(b.get("color")) or "#262626", FONT_NAME.get(b.get("font")) or d.theme["body"], bold=bool(b.get("b")), italic=bool(b.get("i")), underline=bool(b.get("u")))
        shape = P.text_box(sl, x, y, w, max(len(lines), 1) * size * 1.3 + (20 * PX if fill else 0), lines, st, fill=fill, pad=10 * PX if fill else 0)
        P.alpha(shape, op)
    rot = num0(b.get("rot"))
    if shape is not None and rot and math.isfinite(rot):
        shape.rotation = rot % 360


def _foot(sl, d: _Deck, n: int, dark: bool) -> None:  # noqa: ANN001
    muted = Style(18, "#cbd5e1" if dark else "#888888", d.theme["body"])
    if d.theme.get("footer"):
        P.text_box(sl, 80, H - 56, 800, 30, [d.theme["footer"]], muted)
    P.text_box(sl, W - 280, H - 56, 200, 30, [f"{n}/{d.total}"], muted.but(align="right"))
    if d.logo:
        P.picture(sl, d.logo[1], W - 80 - 150, 28, 150, 48, fit="contain")


def _native(sl, d: _Deck, s: dict, n: int) -> None:  # noqa: ANN001
    if s.get("layout") == "cover":
        _cover(sl, d, s)
        dark = True
    else:
        dark = _backdrop(sl, d, s)
        st = s.get("st") or {}
        head = _head_font(d, s)
        if s.get("kicker"):
            k, dx, dy = d.part(Style(18, d.accent, head, bold=True, upper=True), st.get("kicker"), dark)
            P.text_box(sl, 80 + dx, 50 + dy, 1100, 30, [s["kicker"]], k)
        title, dx, dy = d.part(Style(48, INK, head, bold=True), st.get("title"), dark)
        P.text_box(sl, 80 + dx, 78 + dy, 1120, 130, [s.get("title") or ""], title)
        _body(sl, d, s, dark)
    for b in s.get("boxes") or []:
        if isinstance(b, dict):
            _element(sl, d, b)
    _foot(sl, d, n, dark)


def deck_pptx(org_id: str, slides: list[dict], theme: dict) -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = P.px(W), P.px(H)
    d = _Deck(org_id, theme, len(slides))
    for i, s in enumerate(slides):
        sl = prs.slides.add_slide(prs.slide_layouts[BLANK_LAYOUT])
        if slide_mode(s)[0] == "native":
            _native(sl, d, s, i + 1)
        else:
            P.picture(sl, slide_png(org_id, s, i + 1, len(slides), theme, 1.5), 0, 0, W, H)
        if s.get("notes"):
            sl.notes_slide.notes_text_frame.text = str(s["notes"])
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()
