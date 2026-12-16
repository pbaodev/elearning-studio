"""Phase 5 - AI Slide Builder độc lập: theme / brand kit tính lúc hiển thị, thao tác lệnh chat, map layout → PPTX (chữ thật),
PDF so với ảnh mẫu (golden image), E2E mức API: tạo từ yêu cầu → dàn ý → slide, sửa, chat → đề xuất → áp dụng, xuất, liên kết Slide item."""
import io
import os
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from helpers import drain_jobs, kit_by
from PIL import Image, ImageChops
from pptx import Presentation
from pptx.oxml.ns import qn
from pptx.util import Emu

from app.modules.slides.deck_ops import apply_ops, convert_layout
from app.modules.slides.pptx_export import deck_pptx, pptx_warnings, slide_mode
from app.modules.slides.render import deck_pdf, slide_png
from app.modules.slides.themes import BUILTIN_THEMES, effective_theme

GOLDEN = Path(__file__).parent / "golden" / "slides"
MAX_DIFF_RATIO = 0.01  # tối đa 1% điểm ảnh lệch rõ (font máy khác có thể làm lệch vài nét)
PIXEL_TOLERANCE = 48
ORG = "golden"  # không có ảnh tải lên: renderer không đọc CSDL

DECK = [
    {"id": "a", "layout": "cover", "kicker": "Khóa nội bộ", "title": "An toàn thông tin cho nhân viên mới", "sub": "Nhận diện lừa đảo, bảo vệ dữ liệu", "bg": "#1e293b", "notes": "Chào mừng mọi người."},
    {"id": "b", "layout": "bullets", "title": "Ba dấu hiệu email lừa đảo", "items": ["Người gửi lạ", "Thúc giục khẩn cấp", "Đường dẫn lạ"], "notes": "Nhấn mạnh dấu hiệu thứ hai."},
    {"id": "c", "layout": "steps", "title": "Quy trình báo cáo", "items": ["Không bấm link", "Chụp màn hình", "Báo IT"]},
    {"id": "d", "layout": "two", "title": "Nên và không nên", "cols": [["Nên", "Kiểm tra người gửi", "Báo IT"], ["Không nên", "Bấm link lạ", "Gửi mật khẩu"]]},
    {"id": "e", "layout": "table", "title": "Mức độ sự cố", "head": ["Mức", "Ví dụ", "Xử lý"], "rows": [["Thấp", "Spam", "Xóa"], ["Cao", "Lộ mật khẩu", "Báo IT"]]},
    {"id": "f", "layout": "stat", "title": "Con số", "stats": [["91%", "tấn công bắt đầu từ email"], ["3 phút", "để báo cáo"]]},
    {"id": "g", "layout": "quote", "title": "Trích dẫn", "quote": "Bảo mật là việc của mọi người", "by": "Trưởng phòng IT"},
    {"id": "h", "layout": "bullets", "title": "Phần tử tự do", "items": ["Một ý"], "boxes": [
        {"id": "t1", "x": 60, "y": 40, "w": 30, "text": "Ghi chú\nhai dòng", "fill": "#fef3c7", "rot": -8},
        {"id": "s1", "kind": "shape", "shape": "round", "x": 10, "y": 70, "w": 20, "h": 15, "fill": "#2563eb", "op": 0.5},
        {"id": "s2", "kind": "shape", "shape": "arrow", "x": 35, "y": 75, "w": 20, "stroke": "#e11d48"}]},
]
BRAND = {"accent": "#e11d48", "font": "modern", "logo": None, "footer": "Công ty demo · Nội bộ"}


def theme(brand: dict | None = BRAND, key: str = "ocean") -> dict:
    return effective_theme(BUILTIN_THEMES[key]["tokens"], brand)


def diff_ratio(a: Image.Image, b: Image.Image) -> float:
    a, b = a.convert("RGB"), b.convert("RGB").resize(a.size)
    d = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > PIXEL_TOLERANCE else 0)
    return sum(d.histogram()[255:]) / (a.width * a.height)


def golden(name: str, img: Image.Image) -> Image.Image:
    """Ảnh mẫu đã duyệt; chạy với UPDATE_GOLDEN=1 để ghi lại sau khi đổi renderer có chủ đích"""
    path = GOLDEN / f"{name}.png"
    if os.environ.get("UPDATE_GOLDEN") or not path.exists():
        GOLDEN.mkdir(parents=True, exist_ok=True)
        img.save(path)
    return Image.open(path)


# ---------- hàm thuần ----------
def test_brand_kit_overrides_theme_color_and_font_and_adds_footer():
    plain = theme(None)
    assert (plain["accent"], plain["font"], plain["bg"], plain["footer"]) == ("#2563eb", "modern", "#f8fafc", "")
    branded = effective_theme(BUILTIN_THEMES["sand"]["tokens"], {"accent": "#E11D48", "font": "clean", "logo": "/api/images/x", "footer": "ACME"})
    assert branded | {"head": None, "body": None} == {"accent": "#e11d48", "font": "clean", "bg": "#fffbeb", "logo": "/api/images/x", "footer": "ACME", "head": None, "body": None}
    assert (branded["head"], branded["body"]) == ("Inter", "Inter")
    # token lạ / thiếu thì lấy theo theme mặc định
    assert effective_theme({"accent": "red", "font": "comic"}, None)["accent"] == BUILTIN_THEMES["classic"]["tokens"]["accent"]


def test_theme_is_applied_at_render_time_not_stored_in_slides():
    a, b = slide_png(ORG, DECK[1], 2, 8, theme(None)), slide_png(ORG, DECK[1], 2, 8, theme(BRAND))
    assert diff_ratio(Image.open(io.BytesIO(a)), Image.open(io.BytesIO(b))) > 0.001  # màu nhấn, nền, chân slide khác nhau
    assert "bg" not in DECK[1] and "accent" not in DECK[1]


def test_apply_ops_keeps_formatting_and_reports_changes():
    slides = [{"id": "1", "layout": "cover", "title": "Bìa"}, {"id": "2", "layout": "bullets", "title": "Ý", "items": ["a", "b"], "st": {"title": {"color": "#ff0000"}}, "boxes": [{"id": "x"}]}]
    out, changes = apply_ops(slides, [
        {"op": "update", "at": 2, "slide": {"title": "Ý mới"}},
        {"op": "insert", "at": 9, "slide": {"layout": "bullets", "title": "Thêm", "items": ["c"], "sub": None}},
        {"op": "move", "at": 3, "to": 2},
        {"op": "delete", "at": 7},  # sai số: bỏ qua
    ])
    assert [s["title"] for s in out] == ["Bìa", "Thêm", "Ý mới"]
    assert out[2]["items"] == ["a", "b"] and out[2]["st"] == {"title": {"color": "#ff0000"}} and out[2]["boxes"] == [{"id": "x"}]
    assert "sub" not in out[1] and out[1]["id"] not in ("1", "2")
    assert changes == ['Sửa slide 2 "Ý": đổi tiêu đề', 'Thêm slide 3 "Thêm"', 'Chuyển slide "Thêm" từ vị trí 3 tới 2']
    assert slides[1]["title"] == "Ý"  # không sửa bộ slide gốc
    one, _ = apply_ops([slides[0]], [{"op": "delete", "at": 1}])
    assert one == [slides[0]]  # không xóa slide cuối cùng


def test_apply_ops_update_ignores_blank_fields_from_ai():
    # AI không thấy ghi chú (slide_summary bỏ notes) nhưng schema bắt trả đủ trường → "" / [] không được xóa nội dung cũ
    slides = [{"id": "1", "layout": "cover", "title": "Bìa", "sub": "Phụ đề", "notes": "Lời giảng dài", "kicker": "K"}]
    out, changes = apply_ops(slides, [{"op": "update", "at": 1, "slide": {
        "layout": "cover", "title": "Bìa mới", "sub": "", "notes": "", "kicker": None, "items": [], "rows": []}}])
    assert out[0] == {"id": "1", "layout": "cover", "title": "Bìa mới", "sub": "Phụ đề", "notes": "Lời giảng dài", "kicker": "K"}
    assert changes == ['Sửa slide 1 "Bìa": đổi tiêu đề']


def test_convert_layout_moves_content_to_new_fields():
    s = {"id": "1", "layout": "bullets", "title": "T", "items": ["Một", "Hai", "Ba"], "st": {"body": {"size": 1.2}}}
    table = convert_layout(s, "table")
    assert table["rows"] == [["Một", ""], ["Hai", ""], ["Ba", ""]] and "items" not in table and table["st"] == s["st"]
    assert convert_layout(table, "two")["cols"] == [["Cột 1", "Một", "Hai"], ["Cột 2", "Ba"]]
    assert convert_layout(table, "steps")["items"] == ["Một", "Hai", "Ba"]


# ---------- PPTX ----------
def _texts(slide) -> list[str]:  # noqa: ANN001
    return [sh.text_frame.text for sh in slide.shapes if sh.has_text_frame and sh.text_frame.text]


def test_pptx_maps_standard_layouts_to_editable_text():
    deck = [*DECK, {"id": "z", "layout": "weird", "title": "Bố cục lạ"}]
    prs = Presentation(io.BytesIO(deck_pptx(ORG, deck, theme())))
    assert (prs.slide_width, prs.slide_height) == (Emu(12192000), Emu(6858000))  # 16:9 như PowerPoint
    s = list(prs.slides)
    assert len(s) == len(deck)
    assert "An toàn thông tin cho nhân viên mới" in _texts(s[0]) and "KHÓA NỘI BỘ" in _texts(s[0])
    assert s[0].notes_slide.notes_text_frame.text == "Chào mừng mọi người."
    # gạch đầu dòng / các bước là đầu dòng thật của PowerPoint, mỗi ý một đoạn
    bullets = next(sh for sh in s[1].shapes if sh.has_text_frame and "Người gửi lạ" in sh.text_frame.text)
    assert [p.text for p in bullets.text_frame.paragraphs] == DECK[1]["items"]
    assert bullets.text_frame.paragraphs[0]._p.find(f"{qn('a:pPr')}/{qn('a:buChar')}") is not None
    steps = next(sh for sh in s[2].shapes if sh.has_text_frame and "Chụp màn hình" in sh.text_frame.text)
    assert steps.text_frame.paragraphs[0]._p.find(f"{qn('a:pPr')}/{qn('a:buAutoNum')}") is not None
    assert {"Nên", "Không nên", "Kiểm tra người gửi\nBáo IT"} <= set(_texts(s[3]))
    table = next(sh.table for sh in s[4].shapes if sh.has_table)
    assert [table.cell(0, i).text for i in range(3)] == ["Mức", "Ví dụ", "Xử lý"] and table.cell(2, 1).text == "Lộ mật khẩu"
    assert {"91%", "3 phút"} <= set(_texts(s[5]))
    assert "“Bảo mật là việc của mọi người”" in _texts(s[6])
    note = next(sh for sh in s[7].shapes if sh.has_text_frame and sh.text_frame.text == "Ghi chú\nhai dòng")
    assert round(note.rotation) == 352
    # màu nhấn của brand kit, font của bộ font, chân slide
    title = next(sh for sh in s[1].shapes if sh.has_text_frame and sh.text_frame.text == "Ba dấu hiệu email lừa đảo")
    run = title.text_frame.paragraphs[0].runs[0]
    assert run.font.name == "Figtree" and run.font.bold and "Công ty demo · Nội bộ" in _texts(s[1])
    # bố cục lạ: ảnh cả slide, không có chữ
    assert slide_mode(deck[-1])[0] == "image" and not _texts(s[-1]) and len(s[-1].shapes) == 1


def test_pptx_warnings_name_image_slides_and_fonts():
    w = pptx_warnings([*DECK, {"id": "z", "layout": "weird"}, {"id": "y", "layout": "bullets", "boxes": [{"id": str(i)} for i in range(25)]}], theme())
    assert w[0].startswith("Slide 9 xuất thành ảnh") and w[1].startswith("Slide 10 xuất thành ảnh vì có hơn 20 phần tử")
    assert any("Figtree, Inter" in x for x in w)


# ---------- PDF: golden image ----------
def test_pdf_pages_match_golden_images():
    th = theme()
    pdf = pdfium.PdfDocument(deck_pdf(ORG, DECK, th))
    assert len(pdf) == len(DECK)
    w, h = pdf[0].get_size()
    assert abs(w / h - 16 / 9) < 0.01
    for i, s in enumerate(DECK):
        page = pdf[i].render(scale=1280 / w).to_pil()
        canvas = Image.open(io.BytesIO(slide_png(ORG, s, i + 1, len(DECK), th)))
        assert diff_ratio(canvas, page) < MAX_DIFF_RATIO, f"trang {i + 1} khác ảnh dựng slide"
        assert diff_ratio(golden(f"{i + 1}-{s['layout']}", canvas), page) < MAX_DIFF_RATIO, f"trang {i + 1} khác ảnh mẫu"


# ---------- E2E mức API ----------
state: dict = {}


def test_reviewer_cannot_use_slide_builder(ctx):
    assert ctx.reviewer("GET", "/api/presentations").status == 403
    assert ctx.reviewer("POST", "/api/presentations", {"prompt": "Bộ slide thử"}).status == 403


def test_create_from_prompt_outline_then_generate(ctx):
    r = ctx.author("POST", "/api/presentations", {"prompt": "Giới thiệu quy trình nghỉ phép cho nhân viên mới", "slideCount": 5})
    assert r.status == 200, r.body
    p = r.body
    assert p["status"] == "outline" and len(p["outline"]) == 5 and p["slides"] == []
    outline = [*p["outline"][:2], {"title": "Quy trình xin nghỉ", "points": ["Gửi đơn", "Quản lý duyệt"]}, *p["outline"][3:]]
    r = ctx.author("PUT", f"/api/presentations/{p['id']}/outline", {"rev": p["rev"], "outline": outline})
    assert r.status == 200 and r.body["outline"][2]["title"] == "Quy trình xin nghỉ"
    assert ctx.author("PUT", f"/api/presentations/{p['id']}/outline", {"rev": p["rev"], "outline": outline}).status == 409  # rev cũ
    r = ctx.author("POST", f"/api/presentations/{p['id']}/generate")
    assert r.status == 200 and r.body["status"] == "generating" and r.body["jobId"]
    assert ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": r.body["rev"], "title": "x"}).status == 400  # đang soạn
    drain_jobs()
    p = ctx.author("GET", f"/api/presentations/{p['id']}").body
    assert p["status"] == "ready" and [s["title"] for s in p["slides"]] == [s["title"] for s in outline]
    assert p["slides"][0]["layout"] == "cover" and p["slides"][2]["layout"] == "steps" and all(s["id"] for s in p["slides"])
    assert ctx.author("POST", f"/api/presentations/{p['id']}/generate").status == 400
    state["p"] = p
    assert any(x["id"] == p["id"] and x["slideCount"] == 5 for x in ctx.author("GET", "/api/presentations").body)


def test_autosave_rejects_stale_rev_and_theme_changes_whole_deck(ctx):
    p = state["p"]
    slides = [{**p["slides"][1], "title": "Đã sửa tay"}, *p["slides"][2:]]
    r = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": p["rev"], "slides": [p["slides"][0], *slides]})
    assert r.status == 200 and r.body["rev"] == p["rev"] + 1 and r.body["slides"][1]["title"] == "Đã sửa tay"
    stale = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": p["rev"], "title": "Ghi chồng"})
    assert stale.status == 409 and stale.body["error"]["code"] == "stale_presentation"
    r = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": r.body["rev"], "themeId": "forest"})
    assert r.body["theme"]["accent"] == "#0f9f6e" and r.body["theme"]["font"] == "clean"
    assert ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": r.body["rev"], "themeId": "không-có"}).status == 400
    state["p"] = r.body


def test_brand_kit_overrides_theme_and_becomes_default(ctx):
    p = state["p"]
    r = ctx.author("POST", "/api/brand-kits", {"name": "Công ty demo", "accent": "#E11D48", "font": "modern", "footer": "Công ty demo · Nội bộ"})
    assert r.status == 200 and r.body["isDefault"] is True and r.body["accent"] == "#e11d48"  # bộ đầu tiên tự là mặc định
    bk = r.body
    r = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": p["rev"], "brandKitId": bk["id"]})
    assert (r.body["theme"]["accent"], r.body["theme"]["font"], r.body["theme"]["footer"], r.body["theme"]["bg"]) == ("#e11d48", "modern", "Công ty demo · Nội bộ", "#ffffff")
    r2 = ctx.author("PUT", f"/api/brand-kits/{bk['id']}", {**{k: bk[k] for k in ("name", "font", "footer")}, "accent": "#7c3aed"})
    assert r2.status == 200
    assert ctx.author("GET", f"/api/presentations/{p['id']}").body["theme"]["accent"] == "#7c3aed"  # sửa brand kit: cả bộ slide đổi
    # bộ slide mới tự dùng brand kit mặc định
    blank = ctx.author("POST", "/api/presentations", {"blank": True, "title": "Trống"}).body
    assert blank["status"] == "ready" and blank["brandKitId"] == bk["id"] and len(blank["slides"]) == 1
    r = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": r.body["rev"], "clearBrandKit": True})
    assert r.body["brandKitId"] is None and r.body["theme"]["accent"] == "#0f9f6e"
    state["p"], state["brand"] = r.body, bk


def test_custom_theme_create_use_delete(ctx):
    p = state["p"]
    th = ctx.author("POST", "/api/slide-themes", {"name": "Xanh công ty", "accent": "#0891b2", "font": "classic", "bg": "#f0f9ff"}).body
    assert any(x["id"] == th["id"] and not x["builtin"] for x in ctx.author("GET", "/api/slide-themes").body)
    r = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": p["rev"], "themeId": th["id"]})
    assert r.body["theme"]["bg"] == "#f0f9ff"
    assert ctx.author("DELETE", f"/api/slide-themes/{th['id']}").body == {"ok": True, "moved": 1}
    p = ctx.author("GET", f"/api/presentations/{p['id']}").body
    assert p["themeId"] == "classic"
    assert ctx.author("DELETE", "/api/slide-themes/classic").status == 400
    state["p"] = p


def test_chat_command_proposes_then_apply_discard_and_stale(ctx):
    p = state["p"]
    msgs = ctx.author("POST", f"/api/presentations/{p['id']}/commands", {"text": "đổi slide 2 thành bảng"}).body
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    prop = msgs[1]
    assert prop["status"] == "proposed" and prop["changes"] == ['Sửa slide 2 "Đã sửa tay": đổi bố cục thành bảng']
    assert ctx.author("GET", f"/api/presentations/{p['id']}").body["slides"][1]["layout"] != "table"  # chưa ghi
    r = ctx.author("POST", f"/api/presentations/{p['id']}/messages/{prop['id']}/apply")
    assert r.status == 200 and r.body["slides"][1]["layout"] == "table" and r.body["slides"][1]["rows"]
    assert ctx.author("POST", f"/api/presentations/{p['id']}/messages/{prop['id']}/apply").status == 400
    # đề xuất cũ khi bộ slide đã đổi
    m2 = ctx.author("POST", f"/api/presentations/{p['id']}/commands", {"text": "thêm slide về câu hỏi thường gặp"}).body[1]
    m3 = ctx.author("POST", f"/api/presentations/{p['id']}/commands", {"text": "xóa slide 3"}).body[1]
    r = ctx.author("POST", f"/api/presentations/{p['id']}/messages/{m3['id']}/apply")
    assert len(r.body["slides"]) == 4
    listed = {m["id"]: m["status"] for m in ctx.author("GET", f"/api/presentations/{p['id']}/messages").body}
    assert listed[m2["id"]] == "stale" and listed[m3["id"]] == "applied"
    stale = ctx.author("POST", f"/api/presentations/{p['id']}/messages/{m2['id']}/apply")
    assert stale.status == 409 and stale.body["error"]["code"] == "stale_proposal"
    m4 = ctx.author("POST", f"/api/presentations/{p['id']}/commands", {"text": "rút còn 3 slide"}).body[1]
    assert ctx.author("POST", f"/api/presentations/{p['id']}/messages/{m4['id']}/discard").body == {"ok": True}
    unknown = ctx.author("POST", f"/api/presentations/{p['id']}/commands", {"text": "làm cho đẹp hơn"}).body[1]
    assert unknown["status"] is None and not unknown["changes"]
    state["p"] = r.body


def test_export_pdf_and_pptx(ctx):
    p = state["p"]
    pdf = ctx.author("GET", f"/api/presentations/{p['id']}/export/pdf")
    assert pdf.status == 200 and pdf.raw.headers["content-type"] == "application/pdf" and len(pdfium.PdfDocument(pdf.body)) == len(p["slides"])
    pptx = ctx.author("GET", f"/api/presentations/{p['id']}/export/pptx")
    assert pptx.status == 200 and "presentationml" in pptx.raw.headers["content-type"]
    assert len(Presentation(io.BytesIO(pptx.body)).slides) == len(p["slides"])
    check = ctx.author("GET", f"/api/presentations/{p['id']}/export/check").body
    assert check["slides"] == len(p["slides"]) and check["pptx"]


def test_slide_item_references_presentation(ctx):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'An toàn')['id']}").body
    deck = next(i for x in k["lessons"] for i in x["items"] if i["type"] == "deck")
    text = next(i for x in k["lessons"] for i in x["items"] if i["type"] == "text")
    assert ctx.author("POST", f"/api/artifacts/{text['id']}/presentation/extract").status == 400
    # tách slide của item thành bộ slide độc lập, item liên kết bộ đó
    p = ctx.author("POST", f"/api/artifacts/{deck['id']}/presentation/extract").body
    item = ctx.author("GET", f"/api/artifacts/{deck['id']}").body
    assert item["presentation"] == {"id": p["id"], "title": deck["title"], "rev": p["rev"]} and len(p["slides"]) == len(item["slides"])
    # trình soạn tự lưu (không gửi presentation) không làm mất liên kết
    assert ctx.author("PATCH", f"/api/artifacts/{deck['id']}", {"content": {"slides": item["slides"]}}).status == 200
    assert ctx.author("GET", f"/api/artifacts/{deck['id']}").body["presentation"]["id"] == p["id"]
    # bộ slide gốc đổi → item vẫn giữ bản chụp cũ cho tới khi bấm cập nhật
    p2 = ctx.author("PUT", f"/api/presentations/{p['id']}", {"rev": p["rev"], "slides": [{**p["slides"][0], "title": "Bìa mới"}, *p["slides"][1:]]}).body
    assert ctx.author("GET", f"/api/artifacts/{deck['id']}").body["slides"][0]["title"] != "Bìa mới"
    r = ctx.author("POST", f"/api/artifacts/{deck['id']}/presentation/sync").body
    assert r["presentation"]["rev"] == p2["rev"]
    assert ctx.author("GET", f"/api/artifacts/{deck['id']}").body["slides"][0]["title"] == "Bìa mới"
    # dùng bộ slide khác cho item, rồi bỏ liên kết
    other = state["p"]
    assert ctx.author("POST", f"/api/artifacts/{deck['id']}/presentation", {"presentationId": other["id"]}).status == 200
    assert len(ctx.author("GET", f"/api/artifacts/{deck['id']}").body["slides"]) == len(other["slides"])
    assert ctx.author("DELETE", f"/api/artifacts/{deck['id']}/presentation").status == 200
    assert "presentation" not in ctx.author("GET", f"/api/artifacts/{deck['id']}").body


def test_delete_presentation(ctx):
    p = state["p"]
    assert ctx.author("DELETE", f"/api/presentations/{p['id']}").status == 200
    assert ctx.author("GET", f"/api/presentations/{p['id']}").status == 404


@pytest.mark.parametrize("bad", [{"prompt": "ab"}, {"prompt": "Đủ dài rồi", "slideCount": 40}, {"prompt": "Đủ dài rồi", "themeId": "x"}])
def test_create_validates_input(ctx, bad):
    assert ctx.author("POST", "/api/presentations", bad).status in (400, 422)
