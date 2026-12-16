"""Thao tác trên bộ slide (hàm thuần): áp danh sách thao tác của lệnh chat, đổi bố cục giữ nội dung, mô tả thay đổi."""
from app.shared.ids import uid

BODY_KEYS = ("sub", "items", "cols", "head", "rows", "stats", "quote", "by")
CONTENT_KEYS = ("layout", "kicker", "title", "notes", *BODY_KEYS)
LAYOUT_NAMES = {"cover": "bìa", "bullets": "gạch đầu dòng", "steps": "các bước", "two": "hai cột", "table": "bảng", "stat": "số liệu",
                "quote": "trích dẫn", "image": "ảnh và ý chính"}


def lines_of(s: dict) -> list[str]:
    """Các ý của slide ở mọi bố cục, để đổi sang bố cục khác mà không mất nội dung"""
    layout = s.get("layout")
    if layout == "two":
        return [str(x) for c in s.get("cols") or [] for x in c[1:] if x]
    if layout == "table":
        return [" · ".join(str(c) for c in r if c) for r in s.get("rows") or []]
    if layout == "stat":
        return [" ".join(str(x) for x in v if x) for v in s.get("stats") or []]
    if layout == "quote":
        return [str(s.get("quote") or "")] if s.get("quote") else []
    if layout == "cover":
        return [str(s["sub"])] if s.get("sub") else []
    return [str(x) for x in s.get("items") or [] if x]


def convert_layout(s: dict, layout: str) -> dict:
    """Đổi bố cục, chuyển nội dung sang trường của bố cục mới"""
    lines = lines_of(s)
    base = {k: v for k, v in s.items() if k not in BODY_KEYS}
    if layout in ("bullets", "steps", "image"):
        return {**base, "layout": layout, "items": lines[:6] or ["Ý chính"]}
    if layout == "two":
        half = (len(lines) + 1) // 2
        return {**base, "layout": layout, "cols": [["Cột 1", *lines[:half]], ["Cột 2", *lines[half:]]]}
    if layout == "table":
        return {**base, "layout": layout, "head": ["Nội dung", "Ghi chú"], "rows": [[x, ""] for x in lines[:8]] or [["", ""]]}
    if layout == "stat":
        return {**base, "layout": layout, "stats": [[x.split(" ")[0], " ".join(x.split(" ")[1:])] for x in lines[:3]] or [["0", "Mô tả"]]}
    if layout == "quote":
        return {**base, "layout": layout, "quote": "; ".join(lines) or s.get("title") or "", "by": ""}
    if layout == "cover":
        return {**base, "layout": layout, "sub": "; ".join(lines)[:120] or None}
    return s


def _label(s: dict) -> str:
    return f'"{s.get("title") or "Slide"}"'


def apply_ops(slides: list[dict], ops: list[dict]) -> tuple[list[dict], list[str]]:
    """Áp các thao tác theo thứ tự trên bản sao bộ slide. at / to là số thứ tự slide (từ 1) tại thời điểm thao tác.
    update chỉ thay phần nội dung (CONTENT_KEYS), giữ định dạng và phần tử tự do người soạn đã đặt. Thao tác sai số thì bỏ qua"""
    out = [dict(s) for s in slides]
    changes: list[str] = []
    for o in ops:
        kind, at = o.get("op"), int(o.get("at") or 0)
        if kind == "insert":
            pos = max(0, min(len(out), at - 1 if at else len(out)))
            s = {**{k: v for k, v in (o.get("slide") or {}).items() if v is not None}, "id": uid("s")}
            out.insert(pos, s)
            changes.append(f"Thêm slide {pos + 1} {_label(s)}")
        elif not 1 <= at <= len(out):
            continue
        elif kind == "delete":
            if len(out) == 1:
                continue
            gone = out.pop(at - 1)
            changes.append(f"Xóa slide {at} {_label(gone)}")
        elif kind == "move":
            to = max(1, min(len(out), int(o.get("to") or at)))
            if to == at:
                continue
            s = out.pop(at - 1)
            out.insert(to - 1, s)
            changes.append(f"Chuyển slide {_label(s)} từ vị trí {at} tới {to}")
        elif kind == "update":
            old = out[at - 1]
            # AI phải trả đủ trường theo schema (kể cả notes nó không thấy): trường rỗng coi như không gửi, giữ nội dung cũ
            patch = {k: v for k, v in (o.get("slide") or {}).items() if k in CONTENT_KEYS and v not in (None, "", [], {})}
            relayout = bool(patch.get("layout")) and patch["layout"] != old.get("layout")
            # đổi bố cục: bỏ các trường nội dung của bố cục cũ; cùng bố cục: chỉ thay trường được gửi
            kept = {k: v for k, v in old.items() if k not in BODY_KEYS} if relayout else old
            new = {k: v for k, v in {**kept, **patch}.items() if v is not None}
            out[at - 1] = new
            what = [f"đổi bố cục thành {LAYOUT_NAMES.get(new.get('layout'), new.get('layout'))}"] if relayout else []
            if new.get("title") != old.get("title"):
                what.append("đổi tiêu đề")
            if not relayout and any(new.get(k) != old.get(k) for k in BODY_KEYS + ("kicker", "notes")):
                what.append("sửa nội dung")
            if what:
                changes.append(f"Sửa slide {at} {_label(old)}: {', '.join(what)}")
    return out, changes
