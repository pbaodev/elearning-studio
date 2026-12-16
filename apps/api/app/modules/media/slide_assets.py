"""Ảnh của slide (ảnh tải lên / AI tạo / ảnh có sẵn) dạng data URI để renderer SVG nhúng vào: dùng cho video, PDF, PPTX."""
import base64
import re

from app.adapters.preset_images import preset_jpeg
from app.modules.media.images import load_image


def picture(org_id: str, img: object) -> str | None:
    """Ảnh của slide dạng data URI: ảnh tải lên/AI tạo đọc từ kho, ảnh có sẵn tải một lần rồi lưu đệm"""
    if not isinstance(img, str) or not img:
        return None
    own = re.match(r"^/api/images/([\w-]+)$", img)
    if own:
        f = load_image(org_id, own.group(1))
        return f"data:{f[0]};base64,{base64.b64encode(f[1]).decode()}" if f else None
    jpg = preset_jpeg(img)
    return f"data:image/jpeg;base64,{base64.b64encode(jpg).decode()}" if jpg else None  # không tải được ảnh thì slide vẫn dựng, chỉ thiếu ảnh


def slide_pictures(org_id: str, s: dict) -> dict[str, str]:
    """Ảnh nền và ảnh chèn của slide, tải trước khi dựng"""
    out: dict[str, str] = {}
    if s.get("layout") != "cover" and s.get("bgImg"):
        p = picture(org_id, s["bgImg"])
        if p:
            out["bg"] = p
    for b in s.get("boxes") or []:
        if isinstance(b, dict) and b.get("kind") == "img":
            p = picture(org_id, b.get("img") or "desk")
            if p:
                out[f"el:{b.get('id')}"] = p
    return out


def picture_bytes(org_id: str, img: object) -> tuple[str, bytes] | None:
    """Ảnh dạng (mime, bytes) cho PPTX"""
    uri = picture(org_id, img)
    if not uri:
        return None
    head, data = uri.split(",", 1)
    return head[5:].split(";")[0], base64.b64decode(data)
