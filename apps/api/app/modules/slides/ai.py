"""AI của Slide Builder: yêu cầu → dàn ý (duyệt trước) → slide; lệnh chat → danh sách thao tác (đề xuất, chưa ghi).
Có tài liệu nguồn thì bám đoạn nguồn [S#] như khi soạn khóa; không có thì dùng kiến thức chung và đánh dấu để người soạn rà."""
import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.adapters.ai import ai_json, is_mock
from app.modules.courses import schemas as S
from app.modules.courses.content import _slide
from app.modules.courses.drafts import NO_SOURCE_TEXT, hits_text, rules_for
from app.modules.slides.deck_ops import CONTENT_KEYS, LAYOUT_NAMES, convert_layout
from app.modules.sources.service import Hit

MIN_SLIDES, MAX_SLIDES, DEFAULT_SLIDES = 3, 20, 8
MAX_POINTS = 5
SLIDE_NULLS = {"sub": None, "items": None, "cols": None, "head": None, "rows": None, "stats": None, "quote": None, "by": None}


class OutlineSlide(BaseModel):
    title: str
    points: list[str] = Field(description="2–4 ý chính của slide, mỗi ý ≤ 12 từ")


class OutlineDraft(BaseModel):
    title: str = Field(description="tên bộ slide")
    slides: list[OutlineSlide]


class DeckOp(BaseModel):
    op: Literal["update", "insert", "delete", "move"]
    at: int = Field(description="số thứ tự slide (từ 1); insert: chèn trước vị trí này, lớn hơn số slide thì thêm cuối")
    to: int | None = Field(description="move: vị trí mới")
    slide: S.Slide | None = Field(description="update / insert: nội dung slide (update giữ định dạng người soạn đặt)")


class DeckOps(BaseModel):
    reply: str = Field(description="một câu nói đã đề xuất gì, hoặc vì sao không làm được")
    ops: list[DeckOp]


def brief_text(brief: dict) -> str:
    return (f"Yêu cầu: {brief.get('prompt') or ''}\nĐối tượng: {brief.get('audience') or 'nhân viên công ty'}"
            + (f"\nGhi chú: {brief['notes']}" if brief.get("notes") else ""))


def outline_queries(brief: dict) -> list[str]:
    return [str(brief.get("prompt") or "")[:300]]


def draft_outline(org_id: str, brief: dict, hits: list[Hit]) -> dict:
    n = int(brief.get("slideCount") or DEFAULT_SLIDES)

    def mock() -> dict:
        heads = list(dict.fromkeys(h.section for h in hits if h.section))
        topic = str(brief.get("prompt") or "Bộ slide").strip().rstrip(".")
        title = topic[:80]
        rest = [{"title": heads[i] if i < len(heads) else f"Phần {i + 1}: {topic[:40]}",
                 "points": [h.text.split(".")[0][:80] for h in hits[i * 2:i * 2 + 2]] or ["Ý chính thứ nhất", "Ý chính thứ hai"]} for i in range(n - 2)]
        return {"title": title, "slides": [{"title": title, "points": [str(brief.get("audience") or "Dành cho nhân viên")]}, *rest,
                                           {"title": "Tóm tắt", "points": ["Điều cần nhớ", "Việc cần làm tiếp"]}]}

    r = ai_json(org_id=org_id, feature="slides_outline", schema=OutlineDraft, mock=mock,
                system=f"""{rules_for(hits)}
Nhiệm vụ: lập dàn ý bộ slide trình chiếu đúng {n} slide. Slide 1 là bìa (tiêu đề bộ slide, 1 ý là phụ đề); slide cuối tóm tắt hoặc kêu gọi hành động.
Mỗi slide một ý lớn, 2–4 ý chính ngắn. Thứ tự hợp lý cho người nghe.""",
                input=f"{brief_text(brief)}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}")
    return {"title": r["title"].strip(), "outline": [{"title": s["title"].strip(), "points": [x.strip() for x in s["points"][:MAX_POINTS] if x.strip()]}
                                                    for s in r["slides"][:MAX_SLIDES]]}


def draft_slides(org_id: str, brief: dict, outline: list[dict], hits: list[Hit]) -> list[dict]:
    """Soạn slide theo dàn ý đã duyệt; mỗi slide một id mới, src trỏ về đoạn nguồn"""
    plan = "\n".join(f"{i + 1}. {s['title']}" + "".join(f"\n   - {p}" for p in s.get("points") or []) for i, s in enumerate(outline))

    def mock() -> dict:
        return {"slides": [{**SLIDE_NULLS, "layout": "cover" if i == 0 else "steps" if "quy trình" in s["title"].lower() else "bullets",
                            "title": s["title"], "sub": (s.get("points") or [None])[0] if i == 0 else None,
                            "items": None if i == 0 else (s.get("points") or ["Ý chính"])[:MAX_POINTS],
                            "notes": f"{s['title']}. " + " ".join(s.get("points") or []), "src": "S1" if hits and i else None}
                           for i, s in enumerate(outline)]}

    r = ai_json(org_id=org_id, feature="slides_generate", schema=S.DeckDraft, mock=mock,
                system=f"""{rules_for(hits)}
Nhiệm vụ: viết bộ slide trình chiếu theo đúng dàn ý (giữ số slide và thứ tự). Slide đầu layout cover.
Mỗi slide ngắn gọn (≤ 5 ý, mỗi ý ≤ 12 từ). Chọn layout hợp nội dung: bullets, steps (quy trình), two (so sánh hai cột), table, stat (số liệu có trong nguồn), quote.
notes: lời người trình bày tự nhiên, 2–4 câu. Mỗi slide nội dung có src khi có nguồn.""",
                input=f"{brief_text(brief)}\n\nDàn ý:\n{plan}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}")
    return [_slide(s, hits) for s in r["slides"]]


# ---------- lệnh chat ----------
LAYOUT_WORDS = {"bảng": "table", "gạch đầu dòng": "bullets", "danh sách": "bullets", "các bước": "steps", "quy trình": "steps",
                "hai cột": "two", "so sánh": "two", "số liệu": "stat", "trích dẫn": "quote", "bìa": "cover"}


def _mock_ops(slides: list[dict], text: str) -> dict:
    """Lệnh mẫu khi chạy không có AI: thêm / xóa / chuyển / đổi bố cục / đổi tiêu đề / rút còn N slide"""
    t = text.strip().lower()
    n = len(slides)
    if m := re.search(r"thêm (?:một )?slide(?: về)? (.+)", t):
        topic = text.strip()[m.start(1):].strip().rstrip(".")
        return {"reply": f'Đề xuất thêm slide "{topic}" ở cuối.', "ops": [{"op": "insert", "at": n + 1, "slide": {"layout": "bullets", "title": topic[:1].upper() + topic[1:], "items": ["Ý chính thứ nhất", "Ý chính thứ hai"], "notes": topic}}]}
    if m := re.search(r"xóa slide (\d+)", t):
        return {"reply": f"Đề xuất xóa slide {m.group(1)}.", "ops": [{"op": "delete", "at": int(m.group(1))}]}
    if m := re.search(r"(?:chuyển|đưa) slide (\d+) (?:lên|xuống|tới|về) (?:vị trí )?(\d+)", t):
        return {"reply": f"Đề xuất chuyển slide {m.group(1)} tới vị trí {m.group(2)}.", "ops": [{"op": "move", "at": int(m.group(1)), "to": int(m.group(2))}]}
    if m := re.search(r"(?:đổi|chuyển) slide (\d+) (?:thành|sang) (.+)", t):
        at, word = int(m.group(1)), m.group(2).strip().rstrip(".")
        layout = next((v for k, v in LAYOUT_WORDS.items() if k in word), None)
        if layout and 1 <= at <= n:
            return {"reply": f"Đề xuất đổi slide {at} sang bố cục {LAYOUT_NAMES[layout]}.", "ops": [{"op": "update", "at": at, "slide": convert_layout(slides[at - 1], layout)}]}
    if m := re.search(r"đổi tiêu đề slide (\d+) thành (.+)", t):
        title = text.strip()[m.start(2):].strip().strip('"').rstrip(".")
        return {"reply": f"Đề xuất đổi tiêu đề slide {m.group(1)}.", "ops": [{"op": "update", "at": int(m.group(1)), "slide": {"title": title}}]}
    if m := re.search(r"(?:rút|giảm|bớt) (?:còn|xuống) (\d+) slide", t):
        keep = max(1, int(m.group(1)))
        # giữ bìa và slide cuối (tóm tắt), bỏ bớt các slide gần cuối
        drop = list(range(n - 1, keep - 1, -1)) if n > keep else []
        return {"reply": f"Đề xuất rút bộ slide còn {keep} slide." if drop else f"Bộ slide đã có {n} slide.", "ops": [{"op": "delete", "at": i} for i in drop]}
    return {"reply": "Mình chưa hiểu lệnh. Thử: \"thêm slide về …\", \"xóa slide 3\", \"đổi slide 2 thành bảng\", \"chuyển slide 4 lên 2\", \"rút còn 6 slide\".", "ops": []}


def slide_summary(slides: list[dict]) -> str:
    """Bộ slide gửi AI: chỉ phần nội dung (không gửi định dạng, ảnh, phần tử tự do)"""
    keys = [k for k in CONTENT_KEYS if k != "notes"]
    return json.dumps([{"n": i + 1, **{k: s[k] for k in keys if s.get(k)}} for i, s in enumerate(slides)], ensure_ascii=False)


def command_ops(org_id: str, brief: dict, slides: list[dict], text: str, hits: list[Hit]) -> dict:
    """Lệnh của người soạn → {reply, ops}; chưa ghi vào bộ slide"""
    if is_mock():
        return _mock_ops(slides, text)
    r = ai_json(org_id=org_id, feature="slides_command", schema=DeckOps, mock=lambda: _mock_ops(slides, text),
                system=f"""{rules_for(hits)}
Bạn sửa bộ slide theo lệnh của người soạn. Trả về các thao tác (update, insert, delete, move) theo số thứ tự slide hiện tại,
áp lần lượt; ít thao tác nhất có thể. Không đổi slide người soạn không nhắc tới. Lệnh không rõ thì ops rỗng và hỏi lại trong reply.""",
                input=f"{brief_text(brief)}\n\nBộ slide hiện tại:\n{slide_summary(slides)}\n\nLệnh: {text}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}")
    return {"reply": r["reply"], "ops": [{k: v for k, v in o.items() if v is not None} for o in r["ops"]]}
