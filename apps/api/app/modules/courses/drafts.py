"""AI soạn khóa học: chi tiết → dàn ý các bài → từng Learning Item (Bài đọc, Slide, Video, Tình huống) soạn từ tài liệu nguồn
theo mục đích của item. Các item trong một bài nối tiếp / bổ trợ nhau: AI được cho biết các item khác của bài để không lặp lại.
Mọi đoạn nội dung phải trích một đoạn căn cứ có mã [S#]."""
import json
import re
from dataclasses import dataclass

from app.adapters.ai import ai_json
from app.modules.courses import schemas as S
from app.modules.courses.duration import NARRATION_WPM, READING_WPM
from app.modules.courses.schemas import NULL_BLOCK
from app.modules.sources.service import Hit

RULES = """Bạn là chuyên gia thiết kế đào tạo nội bộ, viết tiếng Việt rõ ràng, câu ngắn, giọng trung tính.
Quy tắc bắt buộc:
- Chỉ dùng thông tin trong các đoạn nguồn được cấp (mã [S1], [S2]…). Không bịa số liệu, lệnh, quy định.
- Nội dung nào không có căn cứ trong nguồn thì không viết; ghi vào chỗ thiếu căn cứ (gap) để người soạn bổ sung.
- Nếu hai nguồn mâu thuẫn, nêu rõ mâu thuẫn, không tự chọn.
- Không đưa dữ liệu cá nhân, mật khẩu, khóa bí mật vào nội dung.
- Tên, tóm tắt, tiêu đề, dàn ý luôn viết tự nhiên theo mục tiêu đào tạo; không bao giờ ghi chữ "GAP", "thiếu nguồn" hay ghi chú cho người soạn trong các trường này. Phần thiếu căn cứ chỉ nêu trong warnings hoặc khối gap."""

# Khóa tạo chỉ bằng mô tả mục tiêu (không tải tài liệu nguồn): AI dùng kiến thức chung, mọi khối bị đánh dấu "chưa có nguồn" để chuyên gia rà
NO_SOURCE_RULES = """Bạn là chuyên gia thiết kế đào tạo nội bộ, viết tiếng Việt rõ ràng, câu ngắn, giọng trung tính.
Khóa này chưa có tài liệu nguồn, chỉ có mục tiêu do người soạn mô tả. Quy tắc bắt buộc:
- Dùng kiến thức chung, phổ biến, đã được kiểm chứng của lĩnh vực; viết chính xác. Không bịa số liệu, phiên bản, lệnh, API hay tên sản phẩm khi không chắc chắn.
- Quy định, quy trình, số liệu riêng của công ty thì không tự đặt ra; nêu vào khối gap để người soạn bổ sung.
- Không có đoạn nguồn để trích nên để trống src; người soạn và chuyên gia sẽ kiểm tra lại toàn bộ.
- Không đưa dữ liệu cá nhân, mật khẩu, khóa bí mật vào nội dung.
- Tên, tóm tắt, tiêu đề, dàn ý luôn viết tự nhiên theo mục tiêu đào tạo; không ghi chữ "GAP", "thiếu nguồn" hay ghi chú cho người soạn trong các trường này."""
NO_SOURCE_TEXT = "(khóa chưa có tài liệu nguồn: viết theo mục tiêu và kiến thức chung)"


def rules_for(hits: list[Hit]) -> str:
    """Quy tắc soạn: bám đoạn nguồn khi có, không có nguồn thì theo kiến thức chung"""
    return RULES if hits else NO_SOURCE_RULES


@dataclass(frozen=True)
class KitBrief:
    title: str
    goal: str
    audience: str
    goals: list[str]
    takeaways: list[str]
    metrics: list[str]
    skillName: str
    level: int
    practice: str
    targetMinutes: int = 60
    notes: tuple[str, ...] = ()


def brief_text(k: KitBrief) -> str:
    practice = "nhiều" if k.practice == "more" else "ít" if k.practice == "less" else "cân bằng"
    return f"""Khóa học: {k.title}
Mô tả: {k.goal}
Đối tượng: {k.audience}
Mục tiêu: {'; '.join(k.goals)}
Điều cần nhớ: {'; '.join(k.takeaways)}
Kỹ năng: {k.skillName}, khóa đưa người học tới mức {k.level} (1 biết khái niệm, 2 làm được khi có hướng dẫn, 3 làm độc lập)
Lượng luyện tập: {practice}
Thời lượng mục tiêu cả khóa: {k.targetMinutes} phút""" + (f"\nNgười soạn trả lời thêm: {'; '.join(k.notes)}" if k.notes else "")


def hits_text(hits: list[Hit]) -> str:
    return "\n\n".join(f"[S{i + 1}] ({h.sourceName} · {h.section})\n{h.text}" for i, h in enumerate(hits))


# ---------- 1. Chi tiết khóa học ----------
def digest_text(digest: str) -> str:
    """Tóm tắt toàn tài liệu (bước Enrich): AI thấy cả các mục không lọt vào đoạn tìm được"""
    return f"Tóm tắt tài liệu nguồn (toàn cảnh, chỉ để chọn mục; trích dẫn vẫn dùng [S1], [S2]…):\n{digest}\n\n" if digest else ""


def draft_details(org_id: str, goal: str, skills: list[dict], hits: list[Hit], source_names: list[str], sensitive: list[str],
                  digest: str = "") -> dict:
    skill_list = "\n".join(f"{s['id']}: {s['name']}" for s in skills)
    warn = f"Tài liệu có dấu hiệu chứa dữ liệu nhạy cảm: {', '.join(sensitive)}\n" if sensitive else ""
    return ai_json(
        org_id=org_id, feature="kit_details", schema=S.Details,
        system=f"""{rules_for(hits)}
Nhiệm vụ: từ mô tả mục tiêu và tài liệu nguồn, đề xuất chi tiết một khóa học.
- title ngắn (≤ 60 ký tự), desc 1–2 câu.
- 3–4 mục tiêu, 3–5 điều cần nhớ, 2–3 chỉ số thành công đo được.
- Chọn skillId từ danh sách kỹ năng; level 1–3.
- warnings: nêu mâu thuẫn giữa nguồn, nguồn có dữ liệu nhạy cảm, hoặc nguồn không đủ cho mục tiêu.""",
        input=f"Mô tả mục tiêu của người soạn:\n{goal}\n\nKỹ năng có trong khung năng lực:\n{skill_list}\n\nTài liệu nguồn: {', '.join(source_names) or 'không có'}\n{warn}\n{digest_text(digest)}Trích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}",
        mock=lambda: _mock_details(goal, skills, source_names, sensitive),
    )


def _mock_details(goal: str, skills: list[dict], source_names: list[str], sensitive: list[str]) -> dict:
    t = re.split(r"[.,\n]", re.sub(r"^tạo (khóa|bài|bộ)( đào tạo)? ?(cho|về)? ?", "", goal, flags=re.I))[0].strip()[:60] or "Khóa học mới"
    low = goal.lower()
    sk = next((s for s in skills if s["id"] in low or s["name"].lower().split(" (")[0] in low), skills[0] if skills else None)
    warnings = ([] if source_names else ["Chưa có tài liệu nguồn: AI chỉ soạn khung, không viết nội dung chi tiết."]) + [
        f"{s} có dấu hiệu chứa dữ liệu nhạy cảm. Xác nhận phạm vi được dùng trước khi soạn." for s in sensitive]
    return {
        "title": t[:1].upper() + t[1:], "desc": goal[:200], "audience": "Nhân viên liên quan tới nội dung đã mô tả.",
        "goals": ["Nắm được nội dung chính", "Áp dụng vào công việc hằng ngày", "Tránh các lỗi hay gặp"],
        "takeaways": ["Giải thích được khái niệm chính", "Làm đúng các bước cơ bản", "Biết lỗi hay gặp"],
        "metrics": ["Giảm câu hỏi lặp lại gửi bộ phận phụ trách", "Tỷ lệ đạt bài kiểm tra ≥ 80%"],
        "skillId": sk["id"] if sk else "", "level": 2, "practice": "balanced", "warnings": warnings,
    }


# ---------- 2. Dàn ý ----------
OUTLINE_HINT = "Dàn ý cả khóa: 3–8 bài học (sections) theo trình tự học, mỗi bài 3–6 ý chính (items), bao quát đủ các mục tiêu và điều cần nhớ. Luôn trả ít nhất 3 bài."
OUTLINE_GROUNDED = "Chỉ đưa các ý có căn cứ trong nguồn; số bài theo lượng kiến thức trong nguồn, nguồn ít thì dàn ý ngắn lại."


def draft_outline(org_id: str, kit: KitBrief, hits: list[Hit], digest: str = "") -> dict:
    return ai_json(
        org_id=org_id, feature="outline_course", schema=S.SectionsOutline,
        system=f"{rules_for(hits)}\nNhiệm vụ: lập dàn ý các bài học của khóa. {OUTLINE_HINT} {OUTLINE_GROUNDED if hits else ''}",
        input=f"{brief_text(kit)}\n\n{digest_text(digest)}Trích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}",
        mock=lambda: {"sections": [{"t": t, "items": ["Khái niệm chính", "Ví dụ thực tế", "Điều cần lưu ý"]}
                                   for t in ["Tổng quan và khái niệm", "Các bước thực hiện", "Ví dụ thực tế", "Lỗi hay gặp và cách tránh"]]},
    )


def _length_hint(type_: str | None, minutes: int) -> str:
    """độ dài cần viết để thời lượng ước tính (duration.py) khớp kế hoạch: bài đọc 200 từ/phút, lời đọc slide / video 140 từ/phút"""
    if type_ == "text":
        return f" - viết khoảng {minutes * READING_WPM} từ nội dung"
    if type_ in ("deck", "video"):
        return f" - tổng lời đọc khoảng {minutes * NARRATION_WPM} từ"
    return " (viết vừa đủ cho thời lượng này)"


def item_context(item: dict) -> str:
    """Item cần soạn và các item khác trong cùng bài (để nối tiếp, bổ trợ chứ không lặp lại)"""
    points = "\n".join(f"  - {x}" for x in item.get("points") or [])
    others = "\n".join(f"  - {x}" for x in item.get("siblings") or [])
    minutes = item.get("minutes")
    length = f"\nThời lượng dự kiến: khoảng {minutes} phút học{_length_hint(item.get('type'), minutes)}" if minutes else ""
    return (f"Bài học: {item.get('lesson') or item['title']}\nItem cần soạn: {item['title']}\nMục đích của item: {item['summary'] or item['title']}{length}"
            + (f"\nÝ chính item cần dạy:\n{points}" if points else "")
            + (f"\nCác item khác trong bài (người học cũng học các item này; nối tiếp hoặc bổ trợ, không viết lại cùng nội dung):\n{others}" if others else ""))


# ---------- 3. Nội dung ----------
BLOCK_GUIDE = """Khối (block) dùng được: heading (h + p), para (p), list (intro + items), flash (h, p, cards mặt trước f / mặt sau b), accordion (h, p, accordion các mục t/b), tabs (h, p, accordion: mỗi mục là một tab t/b, hợp khi so sánh các lựa chọn), timeline (h, timeline: mốc d, tiêu đề t, mô tả b; hợp với quy trình theo thời gian hoặc lịch sử), sorting (h, p, groups: hoạt động kéo thả mục vào đúng nhóm), table (head, rows), code (h, code), process (h, steps), kc (câu hỏi nhanh: q, choices, correct là chỉ số), image (img, cap), gap (p: mô tả phần thiếu căn cứ).
- 4–8 khối, mở đầu bằng heading, có ít nhất một khối tương tác (flash/accordion/tabs/timeline/sorting/process/table) và kết thúc bằng một kc.
- Mọi khối nội dung (trừ kc, image, gap) phải có src là mã đoạn nguồn dùng làm căn cứ.
- Ý chính không tìm thấy trong nguồn: viết khối gap nêu rõ thiếu gì."""


def draft_text(org_id: str, kit: KitBrief, item: dict, hits: list[Hit]) -> dict:
    """Bài đọc: một danh sách khối theo mục đích và ý chính của item (không chia phần bài, không có bộ câu hỏi)"""
    def mock() -> dict:
        src = "S1" if hits else None
        points = item.get("points") or [item["title"]]
        return {"img": "office", "blocks": [
            {**NULL_BLOCK, "t": "heading", "h": item["title"], "p": hits[0].text[:200] if hits else f"Nội dung về {item['title']}.", "src": src},
            {**NULL_BLOCK, "t": "list", "intro": "Ý chính:", "items": points, "src": src},
            *([] if hits else [{**NULL_BLOCK, "t": "gap", "p": "Chưa có tài liệu nguồn cho bài này."}]),
            {**NULL_BLOCK, "t": "kc", "q": f'Ý nào thuộc "{item["title"]}"?', "choices": [points[0], "Không liên quan"], "correct": 0},
        ]}

    return ai_json(
        org_id=org_id, feature="gen_text", schema=S.TextDraft, strong=True,
        system=f"{rules_for(hits)}\nNhiệm vụ: viết một Bài đọc (Learning Item dạng văn bản) đúng mục đích của item, đủ ý, chính xác, có ví dụ. Bài đọc là một chuỗi khối liền mạch, không chia thành nhiều bài.\n{BLOCK_GUIDE}",
        input=f"{brief_text(kit)}\n\n{item_context(item)}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}",
        mock=mock,
    )


SLIDE_NULLS = {"sub": None, "items": None, "cols": None, "head": None, "rows": None, "stats": None, "quote": None, "by": None}


def draft_deck(org_id: str, kit: KitBrief, item: dict, titles: list[str], hits: list[Hit], for_video: bool = False) -> dict:
    titles_text = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(titles))

    def mock() -> dict:
        return {"slides": [{**SLIDE_NULLS, "layout": "cover" if i == 0 else "bullets", "title": t, "sub": kit.goal[:80] if i == 0 else None,
                            "items": None if i == 0 else kit.goals[:3], "notes": f"Phần {t}. {kit.goals[0] if kit.goals else ''}", "src": "S1" if hits else None}
                           for i, t in enumerate(titles)]}

    return ai_json(
        org_id=org_id, feature="gen_video" if for_video else "gen_deck", schema=S.DeckDraft,
        system=f"""{rules_for(hits)}
Nhiệm vụ: viết {'kịch bản video dạng slide + lời đọc' if for_video else 'bộ slide'} theo danh sách tiêu đề. Mỗi slide ngắn gọn (≤ 5 ý, mỗi ý ≤ 12 từ). Slide đầu layout cover.
Chọn layout hợp nội dung: bullets, steps (quy trình), two (so sánh hai cột), table, stat (số liệu có trong nguồn), quote.
notes: lời đọc tự nhiên {'3–5 câu, đây là lời đọc của giọng AI' if for_video else '2–4 câu'}. Mỗi slide nội dung có src.""",
        input=f"{brief_text(kit)}\n\n{item_context(item)}\n\nTiêu đề các slide:\n{titles_text}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}",
        mock=mock,
    )


def draft_scenario(org_id: str, kit: KitBrief, item: dict, o: dict, hits: list[Hit]) -> dict:
    def mock() -> dict:
        name, *role = o["character"].split(" · ")
        return {
            "character": {"name": name or "Chị Lan", "role": " · ".join(role) or "Trưởng nhóm"}, "learner": o["learner"], "intro": o["situation"],
            "scenes": [{"title": f"Cảnh {i + 1}", "goal": g, "line": f"Em xử lý việc này thế nào? ({g.lower()})", "choices": [
                {"t": "Em làm theo đúng quy trình và hỏi lại chỗ chưa rõ.", "ok": "good", "reply": "Tốt, cách đó an toàn nhất."},
                {"t": "Em làm trước rồi báo sau.", "ok": "neutral", "reply": "Được, nhưng nên báo trước để tránh rủi ro."},
                {"t": "Em làm theo cách quen, không cần xem quy trình.", "ok": "bad", "reply": "Cách đó dễ sai nếu quy trình vừa thay đổi."},
            ]} for i, g in enumerate(o["goals"])],
        }

    goals = "\n".join(f"{i + 1}. {g}" for i, g in enumerate(o["goals"]))
    return ai_json(
        org_id=org_id, feature="gen_scenario", schema=S.ScenarioDraft,
        system=f"{rules_for(hits)}\nNhiệm vụ: viết tình huống hội thoại luyện tập. Mỗi cảnh ứng với một mục tiêu: nhân vật nói một câu (line), người học chọn 1 trong 3 lựa chọn (1 good: tốt nhất, 1 neutral: chấp nhận được nhưng chưa tối ưu, 1 bad: sai hoặc rủi ro), nhân vật đáp lại (reply) giải thích hệ quả dựa trên nguồn. Lời thoại tự nhiên như chat công việc.",
        input=f"{brief_text(kit)}\n\n{item_context(item)}\nNhân vật: {o['character']}\nNgười học đóng vai: {o['learner']}\nBối cảnh: {o['situation']}\nMục tiêu từng cảnh:\n{goals}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}",
        mock=mock,
    )


# ---------- 4. Gợi ý tên và mục đích cho item mới ----------
def suggest_plan_item(org_id: str, kit: KitBrief, type_: str, instruction: str) -> dict:
    return ai_json(
        org_id=org_id, feature="plan_item", schema=S.PlanItemDraft,
        system="Đặt tên ngắn (≤ 60 ký tự) và mục đích 1–2 câu cho một tài liệu mới trong khóa học, theo hướng dẫn của người soạn. Tiếng Việt.",
        input=f"{brief_text(kit)}\nDạng: {type_}\nHướng dẫn: {instruction}",
        mock=lambda: {"title": instruction[:60], "summary": instruction},
    )


# ---------- 5. Sửa bằng AI một phần nội dung ----------
def ai_rewrite(org_id: str, current: dict, instruction: str, hits: list[Hit]) -> str:
    r = ai_json(
        org_id=org_id, feature="ai_edit", schema=S.Loose,
        system=f"{rules_for(hits)}\nNhiệm vụ: sửa phần nội dung JSON theo yêu cầu của người soạn, giữ nguyên cấu trúc, giữ mã nguồn src nếu vẫn đúng.",
        input=f"Yêu cầu: {instruction}\n\nNội dung hiện tại (JSON):\n{json.dumps(current, ensure_ascii=False)}\n\nTrích đoạn nguồn:\n{hits_text(hits) or NO_SOURCE_TEXT}",
        mock=lambda: {"json": json.dumps(current, ensure_ascii=False)},
    )
    return str(r.get("json") or r.get("json_") or "")
