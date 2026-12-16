"""Thao tác mức thấp với python-pptx: hộp chữ có định dạng, đầu dòng, ảnh cắt vừa khung, hình khối, độ trong suốt.
Tọa độ theo khung SVG 1280×720 (media/slide_svg.py) để PPTX và PDF cùng bố cục: 1 px = 9525 EMU, 1 px chữ = 0,75 pt."""
import io
from dataclasses import dataclass, replace

from lxml import etree
from PIL import Image
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

EMU_PER_PX = 9525
ALIGN = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}


def px(v: float) -> Emu:
    return Emu(int(round(v * EMU_PER_PX)))


def rgb(hex_: str) -> RGBColor:
    return RGBColor.from_string(hex_.lstrip("#")[:6].upper())


@dataclass(frozen=True)
class Style:
    """Định dạng một đoạn chữ (cỡ theo px của khung 1280)"""
    size: float = 22
    color: str = "#262626"
    font: str | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    align: str | None = None
    upper: bool = False

    def but(self, **kw: object) -> "Style":
        return replace(self, **kw)


def _run_style(run, st: Style) -> None:  # noqa: ANN001 - run của python-pptx
    f = run.font
    f.size = Pt(st.size * 0.75)
    f.bold, f.italic, f.underline = st.bold, st.italic, st.underline
    f.color.rgb = rgb(st.color)
    if st.font:
        f.name = st.font


def _bullet(p, kind: str | None, color: str, size: float) -> None:  # noqa: ANN001
    """Đầu dòng thật của PowerPoint (người dùng sửa, thêm dòng vẫn giữ đầu dòng)"""
    if not kind:
        return
    ppr = p._p.get_or_add_pPr()
    indent = int(size * 1.4 * EMU_PER_PX)
    ppr.set("marL", str(indent))
    ppr.set("indent", str(-indent))
    clr = etree.SubElement(ppr, qn("a:buClr"))
    etree.SubElement(clr, qn("a:srgbClr"), val=color.lstrip("#").upper())
    if kind == "number":
        etree.SubElement(ppr, qn("a:buFont"), typeface="+mj-lt")
        etree.SubElement(ppr, qn("a:buAutoNum"), type="arabicPeriod")
    else:
        etree.SubElement(ppr, qn("a:buFont"), typeface="Arial")
        etree.SubElement(ppr, qn("a:buChar"), char="•")


def text_box(sl, x: float, y: float, w: float, h: float, paras: list[str], st: Style, *, bullet: str | None = None,
             bullet_color: str = "#000000", gap: float = 0, fill: str | None = None, pad: float = 0, anchor: str = "top"):  # noqa: ANN001, ANN201
    """Hộp chữ: mỗi phần tử của paras là một đoạn; gap là khoảng cách sau mỗi đoạn (px)"""
    tb = sl.shapes.add_textbox(px(x), px(y), px(max(w, 1)), px(max(h, 1)))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE if anchor == "middle" else MSO_ANCHOR.TOP
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, px(pad))
    for i, text in enumerate(paras or [""]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        if st.align in ALIGN:
            p.alignment = ALIGN[st.align]
        if gap:
            p.space_after = Pt(gap * 0.75)
        _bullet(p, bullet, bullet_color, st.size)
        run = p.add_run()
        run.text = str(text).upper() if st.upper else str(text)
        _run_style(run, st)
    if fill:
        tb.fill.solid()
        tb.fill.fore_color.rgb = rgb(fill)
    return tb


def alpha(shape, opacity: float) -> None:  # noqa: ANN001
    """Độ đậm của màu nền / nét (0–1) bằng a:alpha trong srgbClr"""
    if not 0 < opacity < 1:
        return
    for clr in shape._element.iter(qn("a:srgbClr")):
        for old in clr.findall(qn("a:alpha")):
            clr.remove(old)
        etree.SubElement(clr, qn("a:alpha"), val=str(int(opacity * 100000)))


def rect(sl, x: float, y: float, w: float, h: float, fill: str | None, *, stroke: str | None = None, sw: float = 0,
         shape: str = "rect", opacity: float = 1):  # noqa: ANN001, ANN201
    kind = {"round": MSO_SHAPE.ROUNDED_RECTANGLE, "circle": MSO_SHAPE.OVAL}.get(shape, MSO_SHAPE.RECTANGLE)
    sp = sl.shapes.add_shape(kind, px(x), px(y), px(max(w, 1)), px(max(h, 1)))
    if fill:
        sp.fill.solid()
        sp.fill.fore_color.rgb = rgb(fill)
    else:
        sp.fill.background()
    if stroke:
        sp.line.color.rgb = rgb(stroke)
        sp.line.width = px(sw)
    else:
        sp.line.fill.background()
    if shape == "round":
        sp.adjustments[0] = min(0.5, 18 / max(min(w, h), 1))
    sp.shadow.inherit = False
    alpha(sp, opacity)
    return sp


def line(sl, x1: float, y1: float, x2: float, y2: float, color: str, width: float, arrow: bool = False):  # noqa: ANN001, ANN201
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, px(x1), px(y1), px(x2), px(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = px(width)
    if arrow:
        etree.SubElement(c.line._get_or_add_ln(), qn("a:tailEnd"), type="triangle", w="med", len="med")
    return c


def picture(sl, data: bytes, x: float, y: float, w: float, h: float, *, fit: str = "cover"):  # noqa: ANN001, ANN201
    """Ảnh vào khung: cover cắt cho kín khung (như object-fit: cover), contain giữ nguyên ảnh nằm gọn trong khung"""
    with Image.open(io.BytesIO(data)) as im:
        iw, ih = im.size
    ratio, box = iw / ih, w / h
    if fit == "contain":
        nw, nh = (w, w / ratio) if ratio > box else (h * ratio, h)
        return sl.shapes.add_picture(io.BytesIO(data), px(x + w - nw), px(y + (h - nh) / 2), px(nw), px(nh))
    pic = sl.shapes.add_picture(io.BytesIO(data), px(x), px(y), px(w), px(h))
    if ratio > box:
        cut = (1 - box / ratio) / 2
        pic.crop_left = pic.crop_right = cut
    elif ratio < box:
        cut = (1 - ratio / box) / 2
        pic.crop_top = pic.crop_bottom = cut
    return pic
