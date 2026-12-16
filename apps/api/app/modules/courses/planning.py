"""Kế hoạch khóa (Lesson Plan): số bài theo thời lượng mục tiêu, chọn định dạng item theo loại kiến thức, thời lượng dự kiến
từng item, khớp tổng thời lượng với mục tiêu (±20%), chuẩn hóa kế hoạch và so khác biệt giữa hai bản.

Kế hoạch lưu ở kits.details.outline:
  {"sections": [{"id", "t", "summary", "items": [ý chính], "objectives": [{id, text, bloom, unitIds}], "unitIds": [...],
                 "plan": [{"id", "type", "title", "purpose", "minutes", "objectiveIds"}]}],
   "unassigned": [unit id không thuộc bài nào], "warnings": [...]}
Thời lượng mục tiêu ở kits.details.targetMinutes. Hàm thuần, không đọc CSDL.
"""
import math
from collections import Counter

from app.shared.ids import uid

DEFAULT_TARGET_MINUTES = 60  # GAP-ANALYSIS Q4
MINUTES_PER_LESSON = 12
MIN_LESSONS, MAX_LESSONS = 2, 12
UNITS_PER_LESSON = 2  # ít nhất ~2 đơn vị kiến thức mỗi bài, tài liệu ít thì ít bài
TOLERANCE = 0.2
PLAN_TYPES = ("text", "deck", "video", "scenario", "exam")
QUIZ = "exam"
# thời lượng dự kiến khởi điểm / tối thiểu / tối đa của một item (phút)
DEFAULT_MINUTES = {"text": 8, "deck": 6, "video": 5, "scenario": 6, "exam": 5}
MIN_MINUTES = {"text": 3, "deck": 3, "video": 2, "scenario": 3, "exam": 3}
MAX_MINUTES = {"text": 25, "deck": 20, "video": 12, "scenario": 15, "exam": 15}
MAX_FORMATS = 3  # không tính Quiz cuối bài
BLOOM = ("remember", "understand", "apply", "analyze", "evaluate", "create")
KNOW, PROCEDURE, DECIDE = ("concept", "definition", "fact"), ("procedure",), ("rule", "warning")
VIDEO_AT = 4  # bài có nhiều khái niệm thì thêm video
MINUTES_PER_UNIT = 4  # một đơn vị kiến thức đủ cho khoảng 4 phút nội dung dạy; AI không viết thêm ngoài tài liệu


def lesson_count(target_minutes: int, unit_count: int) -> int:
    """Số bài theo thời lượng; có tài liệu thì không nhiều bài hơn lượng kiến thức cho phép"""
    by_time = round(target_minutes / MINUTES_PER_LESSON)
    n = max(MIN_LESSONS, min(MAX_LESSONS, by_time))
    if unit_count:
        n = min(n, max(MIN_LESSONS, math.ceil(unit_count / UNITS_PER_LESSON)))
    return n


def choose_formats(unit_kinds: list[str], practice: str = "balanced") -> list[str]:
    """Định dạng item theo loại kiến thức của bài: khái niệm → Bài đọc (nhiều thì thêm Video); quy trình → Slide;
    quy định / tình huống cần quyết định → Tình huống. Bài luôn kết thúc bằng Quiz."""
    c = Counter(unit_kinds)
    know, proc, decide = sum(c[k] for k in KNOW), sum(c[k] for k in PROCEDURE), sum(c[k] for k in DECIDE)
    out = []
    if know or not unit_kinds or (decide and not proc):
        out.append("text")
    if proc:
        out.append("deck")
    if know >= VIDEO_AT and practice != "less":
        out.append("video")
    if decide >= 2 or (practice == "more" and "scenario" not in out):
        out.append("scenario")
    return [*list(dict.fromkeys(out))[:MAX_FORMATS], QUIZ]


def item_title(type_: str, lesson_title: str) -> str:
    names = {"text": "", "deck": "Slide: ", "video": "Video: ", "scenario": "Tình huống: ", "exam": "Kiểm tra: "}
    return f"{names[type_]}{lesson_title}"


def plan_items(lesson_title: str, formats: list[str], objective_ids: list[str]) -> list[dict]:
    return [{"id": uid("p"), "type": f, "title": item_title(f, lesson_title), "purpose": "", "minutes": DEFAULT_MINUTES[f], "objectiveIds": objective_ids}
            for f in formats]


def total_minutes(sections: list[dict]) -> int:
    return sum(int(i.get("minutes") or 0) for s in sections for i in s.get("plan") or [])


def within(total: int, target: int) -> bool:
    return abs(total - target) <= target * TOLERANCE


def fit_minutes(sections: list[dict], target: int) -> list[dict]:
    """Co giãn thời lượng các item theo tỷ lệ để tổng gần thời lượng mục tiêu (trong giới hạn từng loại)"""
    total = total_minutes(sections)
    if not total or not target:
        return sections
    scale = target / total
    return [{**s, "plan": [{**i, "minutes": max(MIN_MINUTES[i["type"]], min(MAX_MINUTES[i["type"]], round(i["minutes"] * scale)))}
                           for i in s.get("plan") or []]} for s in sections]


def _objectives(raw: list, unit_ids: set[str]) -> list[dict]:
    out = []
    for o in raw or []:
        o = o if isinstance(o, dict) else {"text": str(o)}
        text_ = str(o.get("text") or "").strip()
        if text_:
            out.append({"id": o.get("id") or uid("o"), "text": text_, "bloom": o.get("bloom") if o.get("bloom") in BLOOM else "understand",
                        "unitIds": [u for u in o.get("unitIds") or [] if u in unit_ids]})
    return out


def _items(raw: list, objective_ids: list[str]) -> list[dict]:
    out = []
    for i in raw or []:
        if i.get("type") not in PLAN_TYPES:
            continue
        minutes = int(i.get("minutes") or DEFAULT_MINUTES[i["type"]])
        objs = [o for o in i.get("objectiveIds") or [] if o in objective_ids] or objective_ids
        out.append({"id": i.get("id") or uid("p"), "type": i["type"], "title": str(i.get("title") or "").strip() or item_title(i["type"], "Bài"),
                    "purpose": str(i.get("purpose") or "").strip(), "minutes": max(1, minutes), "objectiveIds": objs})
    return out


def normalize(sections: list[dict], units: dict[str, dict], practice: str = "balanced") -> list[dict]:
    """Bài có id, mục tiêu có id; unit phải thuộc tài liệu của khóa; bài chưa có item thì chọn theo loại kiến thức;
    Quiz luôn đứng cuối bài"""
    known = set(units)
    out = []
    for s in sections:
        title = str(s.get("t") or "").strip()
        if not title:
            continue
        unit_ids = list(dict.fromkeys(u for u in s.get("unitIds") or [] if u in known))
        objectives = _objectives(s.get("objectives") or [], known)
        unit_ids = list(dict.fromkeys([*unit_ids, *[u for o in objectives for u in o["unitIds"]]]))
        oids = [o["id"] for o in objectives]
        items = _items(s.get("plan") or [], oids) or plan_items(title, choose_formats([units[u]["kind"] for u in unit_ids], practice), oids)
        quiz = [i for i in items if i["type"] == QUIZ][:1]
        items = [i for i in items if i["type"] != QUIZ] + quiz
        out.append({"id": s.get("id") or uid("l"), "t": title, "summary": str(s.get("summary") or "").strip(),
                    "items": [str(x) for x in s.get("items") or [] if str(x).strip()], "objectives": objectives, "unitIds": unit_ids, "plan": items,
                    "formats": [i["type"] for i in items if i["type"] != QUIZ] or ["text"]})
    return out[:MAX_LESSONS]


def coverage_warnings(sections: list[dict], units: dict[str, dict], target: int) -> tuple[list[str], list[str]]:
    """(unit không thuộc bài nào, cảnh báo): bỏ sót kiến thức, mục tiêu không có căn cứ, thời lượng lệch mục tiêu"""
    used = {u for s in sections for u in s["unitIds"]}
    unassigned = [u for u in units if u not in used]
    warnings = []
    if unassigned:
        warnings.append(f"{len(unassigned)} đơn vị kiến thức trong tài liệu chưa thuộc bài nào (có thể bỏ sót).")
    if units:
        bare = [o["text"] for s in sections for o in s["objectives"] if not o["unitIds"] and not s["unitIds"]]
        if bare:
            warnings.append(f"{len(bare)} mục tiêu chưa có đơn vị kiến thức làm căn cứ: {'; '.join(bare[:3])}")
    no_obj = [s["t"] for s in sections if not s["objectives"]]
    if no_obj:
        warnings.append(f"Bài chưa có mục tiêu: {', '.join(no_obj[:4])}")
    total = total_minutes(sections)
    teach = sum(int(i.get("minutes") or 0) for s in sections for i in s["plan"] if i["type"] != QUIZ)
    if units and teach > len(units) * MINUTES_PER_UNIT * (1 + TOLERANCE):
        warnings.append(f"Tài liệu chỉ có {len(units)} đơn vị kiến thức (khoảng {len(units) * MINUTES_PER_UNIT} phút nội dung) cho {teach} phút "
                        "item dạy: AI không viết thêm ngoài tài liệu nên item sẽ ngắn hơn kế hoạch. Bổ sung tài liệu hoặc giảm thời lượng.")
    if not within(total, target):
        warnings.append(f"Tổng thời lượng dự kiến {total} phút lệch quá 20% so với mục tiêu {target} phút.")
    return unassigned, warnings


def fit_to_target(sections: list[dict], target: int) -> list[dict]:
    """Co giãn thời lượng; vẫn dài quá mục tiêu (do thời lượng tối thiểu từng loại) thì bỏ bớt item phụ của bài nhiều item nhất"""
    secs = fit_minutes(sections, target)
    while total_minutes(secs) > target * (1 + TOLERANCE):
        extra = [(len([i for i in s["plan"] if i["type"] != QUIZ]), n) for n, s in enumerate(secs)]
        count, n = max(extra)
        if count <= 1:
            break
        body = [i for i in secs[n]["plan"] if i["type"] != QUIZ][:-1]
        plan = body + [i for i in secs[n]["plan"] if i["type"] == QUIZ]
        secs = fit_minutes([*secs[:n], {**secs[n], "plan": plan, "formats": [i["type"] for i in body]}, *secs[n + 1:]], target)
    return secs


def build_outline(sections: list[dict], units: dict[str, dict], target: int, practice: str = "balanced", fit: bool = True) -> dict:
    """Kế hoạch hoàn chỉnh từ các bài AI đề xuất / người soạn sửa. fit: co giãn thời lượng theo mục tiêu (người soạn tự sửa
    thời lượng thì không co giãn, chỉ cảnh báo)"""
    secs = normalize(sections, units, practice)
    secs = fit_to_target(secs, target) if fit else secs
    unassigned, warnings = coverage_warnings(secs, units, target)
    return {"sections": secs, "unassigned": unassigned, "warnings": warnings, "totalMinutes": total_minutes(secs)}


def diff(old: dict, new: dict, old_target: int, new_target: int) -> list[str]:
    """Các thay đổi dạng chữ giữa hai kế hoạch (so theo id bài / item) để người soạn đọc trước khi áp dụng"""
    out = []
    if old_target != new_target:
        out.append(f"Thời lượng mục tiêu: {old_target} → {new_target} phút")
    a = {s["id"]: s for s in old.get("sections") or []}
    b = {s["id"]: s for s in new.get("sections") or []}
    for sid, s in b.items():
        if sid not in a:
            out.append(f"Thêm bài \"{s['t']}\" ({', '.join(i['title'] for i in s['plan'])})")
    for sid, s in a.items():
        if sid not in b:
            out.append(f"Bỏ bài \"{s['t']}\"")
    order_a = [x for x in a if x in b]
    order_b = [x for x in b if x in a]
    if order_a != order_b:
        out.append("Đổi thứ tự bài: " + " → ".join(f"\"{b[x]['t']}\"" for x in order_b))
    for sid in order_b:
        x, y = a[sid], b[sid]
        if x["t"] != y["t"]:
            out.append(f"Đổi tên bài \"{x['t']}\" → \"{y['t']}\"")
        ia, ib = {i["id"]: i for i in x["plan"]}, {i["id"]: i for i in y["plan"]}
        out += [f"Bài \"{y['t']}\": thêm {i['title']} ({i['minutes']} phút)" for k, i in ib.items() if k not in ia]
        out += [f"Bài \"{y['t']}\": bỏ {i['title']}" for k, i in ia.items() if k not in ib]
        for k in ia.keys() & ib.keys():
            if ia[k]["type"] != ib[k]["type"]:
                out.append(f"Bài \"{y['t']}\": đổi \"{ia[k]['title']}\" sang dạng {ib[k]['type']}")
        if [o["text"] for o in x["objectives"]] != [o["text"] for o in y["objectives"]]:
            out.append(f"Bài \"{y['t']}\": sửa mục tiêu ({len(y['objectives'])} mục tiêu)")
    ta, tb = total_minutes(old.get("sections") or []), total_minutes(new.get("sections") or [])
    if ta != tb:
        out.append(f"Tổng thời lượng dự kiến: {ta} → {tb} phút")
    return out
