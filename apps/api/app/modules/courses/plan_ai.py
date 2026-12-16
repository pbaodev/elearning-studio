"""AI cho Plan workspace: hỏi lại khi brief thiếu (Clarify), lập kế hoạch bài học từ đơn vị kiến thức, sửa kế hoạch theo lệnh chat.
Mỗi hàm có bản giả lập tất định để test (AI_PROVIDER=mock)."""
import json
import re
from typing import Literal

from pydantic import BaseModel

from app.adapters.ai import ai_json
from app.modules.courses.drafts import KitBrief, brief_text, digest_text, rules_for
from app.modules.courses.planning import BLOOM, DEFAULT_MINUTES, MAX_LESSONS, PLAN_TYPES, lesson_count
from app.shared.ids import uid

MAX_QUESTIONS = 3
DURATION_OPTIONS = ["30 phút", "45 phút", "60 phút", "90 phút"]
Field_ = Literal["audience", "targetMinutes", "level", "focus"]


class Question(BaseModel):
    field: Field_
    q: str
    options: list[str]


class Questions(BaseModel):
    questions: list[Question]


class ObjectiveOut(BaseModel):
    text: str
    bloom: Literal["remember", "understand", "apply", "analyze", "evaluate", "create"]
    units: list[str]


class ItemOut(BaseModel):
    id: str | None
    type: Literal["text", "deck", "video", "scenario", "exam"]
    title: str
    purpose: str
    minutes: int


class LessonOut(BaseModel):
    id: str | None
    t: str
    summary: str
    points: list[str]
    objectives: list[ObjectiveOut]
    units: list[str]
    items: list[ItemOut] | None


class PlanOut(BaseModel):
    lessons: list[LessonOut]


class CommandOut(BaseModel):
    reply: str
    targetMinutes: int
    lessons: list[LessonOut]


# ---------- Clarify ----------

def _mock_questions(goal: str, audience_known: bool) -> dict:
    low = goal.lower()
    qs = []
    if not re.search(r"\d+\s*(phút|giờ|tiếng|h\b)", low):
        qs.append({"field": "targetMinutes", "q": "Khóa nên dài khoảng bao lâu?", "options": DURATION_OPTIONS})
    if not audience_known and not re.search(r"\b(cho|dành cho)\b|nhân viên|kỹ sư|lập trình viên|quản lý|người mới", low):
        qs.append({"field": "audience", "q": "Ai sẽ học khóa này?", "options": ["Nhân viên mới", "Nhân viên đã có kinh nghiệm", "Quản lý"]})
    return {"questions": qs}


def clarify(org_id: str, goal: str, audience: str, has_sources: bool) -> list[dict]:
    """Tối đa 3 câu hỏi lựa chọn nhanh, chỉ khi brief thiếu thông tin cần để lập kế hoạch (đối tượng, thời lượng, trình độ, trọng tâm)"""
    r = ai_json(org_id=org_id, feature="kit_clarify", schema=Questions,
                system=f"""Bạn giúp người soạn khóa đào tạo nội bộ. Đọc mô tả mục tiêu, hỏi lại TỐI ĐA {MAX_QUESTIONS} câu ngắn, mỗi câu 2–4 lựa chọn,
CHỈ khi thiếu thông tin cần để lập kế hoạch khóa: audience (ai học), targetMinutes (thời lượng; lựa chọn dạng "45 phút"),
level (trình độ đầu vào), focus (trọng tâm khi mục tiêu quá rộng). Đã đủ thì trả danh sách rỗng. Tiếng Việt.""",
                input=f"Mô tả mục tiêu: {goal}\nĐối tượng AI đã đoán: {audience}\nCó tài liệu nguồn: {'có' if has_sources else 'không'}",
                mock=lambda: _mock_questions(goal, False))
    return [{"id": uid("q"), **q} for q in r["questions"][:MAX_QUESTIONS]]


def minutes_of(answer: str) -> int | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(giờ|tiếng|h\b)?", answer.lower())
    if not m:
        return None
    n = float(m.group(1).replace(",", "."))
    return round(n * 60) if m.group(2) else round(n)


# ---------- Lập kế hoạch ----------

PLAN_SYSTEM = """Nhiệm vụ: lập kế hoạch bài học (Lesson Plan) của khóa từ các đơn vị kiến thức [U#].
- Đúng khoảng {n} bài theo trình tự học; mỗi bài 1–3 mục tiêu đo được, có cấp Bloom (remember, understand, apply, analyze, evaluate, create).
- Mỗi mục tiêu ghi units là mã [U#] làm căn cứ; mỗi bài ghi units là mọi unit bài dạy. Mỗi unit nên thuộc đúng một bài, không bỏ sót unit quan trọng.
- points: 3–6 ý chính của bài. summary: 1 câu mục đích bài.
- items để null (hệ thống tự chọn định dạng theo loại kiến thức).
- Không có unit (khóa chưa có tài liệu) thì units để rỗng, lập theo mục tiêu và kiến thức chung."""


def _mock_plan(units: dict[str, dict], codes: dict[str, str], n: int) -> dict:
    code_of = {v: k for k, v in codes.items()}
    groups: list[tuple[str, list[str]]] = []
    for uid_, u in units.items():
        sec = re.sub(r"^mục [\d.]+\s*", "", u["section"]).strip() or u["sourceName"]
        if not groups or groups[-1][0] != sec:
            groups.append((sec, []))
        groups[-1][1].append(uid_)
    while len(groups) > n:  # gộp hai nhóm liền nhau nhỏ nhất
        i = min(range(len(groups) - 1), key=lambda j: len(groups[j][1]) + len(groups[j + 1][1]))
        groups[i:i + 2] = [(groups[i][0], groups[i][1] + groups[i + 1][1])]
    if not groups:
        groups = [(t, []) for t in ["Tổng quan và khái niệm", "Các bước thực hiện", "Ví dụ thực tế", "Lỗi hay gặp và cách tránh"][:n]]
    lessons = []
    for title, ids in groups:
        cs = [code_of[x] for x in ids]
        objs = [{"text": f"{'Áp dụng' if units[x]['kind'] in ('procedure', 'rule') else 'Giải thích'} {units[x]['title'][:60]}",
                 "bloom": "apply" if units[x]["kind"] in ("procedure", "rule") else "understand", "units": [code_of[x]]} for x in ids[:2]] or [
            {"text": f"Nắm được {title.lower()}", "bloom": "understand", "units": []}]
        lessons.append({"id": None, "t": title, "summary": f"Bài về {title.lower()}.", "points": [units[x]["title"] for x in ids[:4]] or ["Khái niệm chính", "Ví dụ thực tế"],
                        "objectives": objs, "units": cs, "items": None})
    return {"lessons": lessons}


def _from_ai(lessons: list[dict], codes: dict[str, str]) -> list[dict]:
    """Bài AI trả (mã U#) → dạng section của kế hoạch (id unit)"""
    def ids(xs: list[str]) -> list[str]:
        return [codes[c.strip("[] ")] for c in xs if c.strip("[] ") in codes]
    out = []
    for le in lessons:
        sec = {"t": le["t"], "summary": le["summary"], "items": le["points"], "unitIds": ids(le["units"]),
               "objectives": [{"text": o["text"], "bloom": o["bloom"] if o["bloom"] in BLOOM else "understand", "unitIds": ids(o["units"])} for o in le["objectives"]]}
        if le.get("id"):
            sec["id"] = le["id"]
        if le.get("items"):
            sec["plan"] = [{**({"id": i["id"]} if i.get("id") else {}), "type": i["type"], "title": i["title"], "purpose": i["purpose"],
                            "minutes": i["minutes"] or DEFAULT_MINUTES[i["type"]]} for i in le["items"] if i["type"] in PLAN_TYPES]
        out.append(sec)
    return out


def draft_plan(org_id: str, brief: KitBrief, target: int, units: dict[str, dict], utext: str, codes: dict[str, str], digest: str, hits: list) -> list[dict]:
    n = lesson_count(target, len(units))
    r = ai_json(org_id=org_id, feature="plan_course", schema=PlanOut, strong=True,
                system=f"{rules_for(hits)}\n{PLAN_SYSTEM.format(n=n)}",
                input=f"{brief_text(brief)}\nThời lượng mục tiêu: {target} phút\n\n{digest_text(digest)}Đơn vị kiến thức:\n{utext or '(không có)'}",
                mock=lambda: _mock_plan(units, codes, n))
    return _from_ai(r["lessons"], codes)


# ---------- Sửa kế hoạch theo lệnh ----------

COMMAND_SYSTEM = f"""Nhiệm vụ: sửa kế hoạch khóa theo lệnh của người soạn và trả về TOÀN BỘ kế hoạch mới.
- Giữ nguyên id của bài và item không đổi; bài / item mới để id null.
- items: danh sách item của bài theo thứ tự, type là text (Bài đọc), deck (Slide), video, scenario (Tình huống, dùng cho luyện tập / thực hành), exam (Quiz cuối bài, luôn đứng cuối); minutes là thời lượng dự kiến.
- Lệnh đổi thời lượng ("rút còn 45 phút") thì đặt targetMinutes và chỉnh số bài / thời lượng item cho khớp; không đổi thì giữ targetMinutes cũ.
- Tối đa {MAX_LESSONS} bài. Mục tiêu có cấp Bloom và units là mã [U#].
- reply: 1–2 câu tiếng Việt nói đã đổi gì (hoặc vì sao không đổi được), viết cho người soạn khóa: không nhắc id, mã U, JSON hay quy tắc kỹ thuật."""


def _plan_json(sections: list[dict], codes: dict[str, str]) -> str:
    code_of = {v: k for k, v in codes.items()}
    def cs(ids: list[str]) -> list[str]:
        return [code_of[x] for x in ids if x in code_of]
    return json.dumps([{"id": s["id"], "t": s["t"], "summary": s["summary"], "points": s["items"], "units": cs(s["unitIds"]),
                        "objectives": [{"text": o["text"], "bloom": o["bloom"], "units": cs(o["unitIds"])} for o in s["objectives"]],
                        "items": [{"id": i["id"], "type": i["type"], "title": i["title"], "purpose": i["purpose"], "minutes": i["minutes"]} for i in s["plan"]]}
                       for s in sections], ensure_ascii=False)


def _echo(s: dict, codes: dict[str, str]) -> dict:
    return json.loads(_plan_json([s], codes))[0]


def _mock_command(text_: str, sections: list[dict], target: int, codes: dict[str, str]) -> dict:
    """Lệnh giả lập: "rút còn 45 phút", "thêm bài thực hành ...", "xóa bài 2", "gộp bài 2 và 3", "đổi tên bài 1 thành ..." """
    low = text_.lower().strip()
    lessons = [_echo(s, codes) for s in sections]
    reply = "Chưa hiểu lệnh, thử: “rút còn 45 phút”, “thêm bài thực hành”, “gộp bài 2 và 3”, “xóa bài 2”."
    m = re.search(r"(\d+)\s*(phút|giờ|tiếng)", low)
    if m and re.search(r"rút|còn|tăng|kéo dài|thời lượng|đổi", low):
        target = minutes_of(m.group(0)) or target
        reply = f"Đã đổi thời lượng mục tiêu thành {target} phút và chỉnh thời lượng từng item."
    elif (g := re.search(r"gộp bài (\d+) (?:và|với) (\d+)", low)) and max(int(g.group(1)), int(g.group(2))) <= len(lessons):
        i, j = sorted((int(g.group(1)) - 1, int(g.group(2)) - 1))
        a, b = lessons[i], lessons[j]
        merged = {**a, "t": f"{a['t']} và {b['t'].lower()}", "points": a["points"] + b["points"], "units": a["units"] + b["units"],
                  "objectives": a["objectives"] + b["objectives"], "items": [x for x in a["items"] if x["type"] != "exam"] + b["items"]}
        lessons = [*lessons[:i], merged, *[x for k, x in enumerate(lessons) if k > i and k != j]]
        reply = f"Đã gộp bài {i + 1} và {j + 1}."
    elif (d := re.search(r"(?:xóa|bỏ) bài (\d+)", low)) and 1 <= int(d.group(1)) <= len(lessons) and len(lessons) > 1:
        lessons.pop(int(d.group(1)) - 1)
        reply = f"Đã bỏ bài {d.group(1)}."
    elif (r := re.search(r"đổi tên bài (\d+) thành (.+)", text_, re.I)) and 1 <= int(r.group(1)) <= len(lessons):
        lessons[int(r.group(1)) - 1]["t"] = r.group(2).strip()
        reply = f"Đã đổi tên bài {r.group(1)}."
    elif "thêm bài" in low:
        title = re.sub(r"^.*thêm bài\s*", "", text_, flags=re.I).strip(" .") or "Thực hành"
        title = title[:1].upper() + title[1:]
        practice = "thực hành" in low or "luyện" in low
        lessons.append({"id": None, "t": title, "summary": f"Bài {title.lower()}.", "points": [title], "units": [],
                        "objectives": [{"text": f"Vận dụng kiến thức của khóa trong {title.lower()}", "bloom": "apply", "units": []}],
                        "items": [{"id": None, "type": "scenario" if practice else "text", "title": f"{'Tình huống' if practice else 'Bài đọc'}: {title}", "purpose": title,
                                   "minutes": DEFAULT_MINUTES["scenario"]}, {"id": None, "type": "exam", "title": f"Kiểm tra: {title}", "purpose": "", "minutes": 5}]})
        reply = f"Đã thêm bài \"{title}\"" + (" với một Tình huống luyện tập." if practice else ".")
    return {"reply": reply, "targetMinutes": target, "lessons": lessons}


def plan_command(org_id: str, brief: KitBrief, text_: str, sections: list[dict], target: int, utext: str, codes: dict[str, str]) -> tuple[str, int, list[dict]]:
    r = ai_json(org_id=org_id, feature="plan_command", schema=CommandOut, strong=True, system=COMMAND_SYSTEM,
                input=f"{brief_text(brief)}\nThời lượng mục tiêu hiện tại: {target} phút\n\nĐơn vị kiến thức:\n{utext or '(không có)'}\n\n"
                      f"Kế hoạch hiện tại (JSON):\n{_plan_json(sections, codes)}\n\nLệnh của người soạn: {text_}",
                mock=lambda: _mock_command(text_, sections, target, codes))
    return r["reply"], max(5, r["targetMinutes"] or target), _from_ai(r["lessons"], codes)
