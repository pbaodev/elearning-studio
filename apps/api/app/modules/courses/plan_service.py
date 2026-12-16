"""Plan workspace: kế hoạch khóa là nguồn sự thật (canvas), chat chỉ là lệnh. Mỗi lệnh AI tạo một đề xuất (kế hoạch mới +
JSON Patch + danh sách thay đổi dạng chữ); người soạn áp dụng thì mới ghi. Kế hoạch đã đổi sau khi đề xuất được tạo
thì đề xuất cũ không áp dụng được nữa (stale), để không ghi đè sửa tay."""
import jsonpatch
from sqlalchemy import func, select, update

from app.modules.courses import plan_ai
from app.modules.courses.planning import DEFAULT_TARGET_MINUTES, build_outline, diff, total_minutes, within
from app.modules.courses.service import brief_of, gather, patch_kit
from app.modules.courses.units import kit_units, units_text
from app.modules.sources.service import source_digest
from app.shared import tables as t
from app.shared.db import db, many, one
from app.shared.errors import AppError, must

MAX_COMMAND_CHARS = 2000
_m = t.plan_messages.c


def target_of(k: dict) -> int:
    return int((k["details"] or {}).get("targetMinutes") or DEFAULT_TARGET_MINUTES)


def outline_of(k: dict) -> dict:
    return (k["details"] or {}).get("outline") or {"sections": []}


def _units(k: dict) -> dict[str, dict]:
    return kit_units(k["orgId"], k["sourceIds"], k["goal"])


def _keep_objective_ids(old: list[dict], new: list[dict]) -> list[dict]:
    """AI trả lại mục tiêu không kèm id: mục tiêu trùng chữ trong cùng bài giữ id cũ để item vẫn tham chiếu đúng"""
    by_lesson = {s["id"]: {o["text"]: o["id"] for o in s.get("objectives") or []} for s in old if s.get("id")}
    out = []
    for s in new:
        ids = by_lesson.get(s.get("id") or "", {})
        out.append({**s, "objectives": [{**o, "id": o.get("id") or ids.get(o["text"])} for o in s.get("objectives") or []]})
    return out


def _shape(sections: list[dict]) -> list:
    """bộ khung kế hoạch (id bài, id item); khung không đổi và mục tiêu không đổi thì giữ nguyên thời lượng người soạn đã sửa"""
    return [(s.get("id"), [i.get("id") for i in s.get("plan") or []]) for s in sections]


def make_plan(k: dict) -> dict:
    """Lập kế hoạch: bài, mục tiêu (Bloom) có unit làm căn cứ, item và thời lượng; số bài theo thời lượng và lượng kiến thức"""
    brief = brief_of(k)
    target = target_of(k)
    units = _units(k)
    utext, codes = units_text(units)
    hits = [] if units else gather(k["orgId"], k["sourceIds"], [brief.goal, *brief.goals[:3]], 5, 12)
    sections = plan_ai.draft_plan(k["orgId"], brief, target, units, utext, codes, source_digest(k["sourceIds"]), hits)
    outline = build_outline(sections, units, target, brief.practice)
    patch_kit(k["id"], {"stage": "outline"}, {"outline": outline, "targetMinutes": target, "job": None})
    return outline


def save_plan(k: dict, sections: list[dict], target: int) -> dict:
    """Người soạn sửa trực tiếp trên canvas: giữ thời lượng đã sửa, tính lại cảnh báo độ phủ / thời lượng"""
    outline = build_outline(sections, _units(k), target, brief_of(k).practice, fit=False)
    patch_kit(k["id"], details={"outline": outline, "targetMinutes": target})
    return outline


def _plan_state(k: dict) -> dict:
    return {"targetMinutes": target_of(k), "sections": outline_of(k).get("sections") or []}


def _base_of(p: dict) -> dict:
    return {"targetMinutes": p["baseTarget"], "sections": p["base"].get("sections") or []}


def _message(m: dict, current: dict | None = None) -> dict:
    """current: kế hoạch hiện tại; đề xuất chưa áp dụng mà kế hoạch đã đổi từ lúc đề xuất thì hiện là stale"""
    p = m["proposal"] or {}
    status = "stale" if m["status"] == "proposed" and current is not None and _base_of(p) != current else m["status"]
    return {"id": m["id"], "role": m["role"], "text": m["text"], "status": status, "createdAt": m["createdAt"],
            **({"changes": p.get("changes") or [], "targetMinutes": p.get("targetMinutes"), "totalMinutes": total_minutes(p["outline"]["sections"]),
                "ops": len(p.get("ops") or [])} if p else {})}


def messages(k: dict) -> list[dict]:
    current = _plan_state(k)
    return [_message(m, current) for m in many(select(t.plan_messages).where(_m.kitId == k["id"]).order_by(_m.createdAt, _m.id))]


def plan_view(k: dict) -> dict:
    outline = outline_of(k)
    target = target_of(k)
    total = total_minutes(outline.get("sections") or [])
    units = _units(k)
    return {"outline": outline, "targetMinutes": target, "totalMinutes": total, "withinTarget": within(total, target) if total else None,
            "units": [{"id": u["id"], "kind": u["kind"], "title": u["title"], "sourceName": u["sourceName"], "section": u["section"], "pageStart": u["pageStart"]}
                      for u in units.values()],
            "clarify": (k["details"] or {}).get("clarify") or {"questions": [], "answers": {}},
            "messages": messages(k), "stage": k["stage"], "job": (k["details"] or {}).get("job")}


def command(k: dict, text_: str, user_id: str) -> dict:
    """Lệnh chat → đề xuất thay đổi (chưa ghi vào kế hoạch)"""
    db().execute(t.plan_messages.insert().values(orgId=k["orgId"], kitId=k["id"], role="user", text=text_[:MAX_COMMAND_CHARS], createdBy=user_id,
                                                 createdAt=func.clock_timestamp()))
    base, target = outline_of(k), target_of(k)
    units = _units(k)
    utext, codes = units_text(units)
    reply, new_target, sections = plan_ai.plan_command(k["orgId"], brief_of(k), text_, base.get("sections") or [], target, utext, codes)
    fit = new_target != target or _shape(sections) != _shape(base.get("sections") or [])
    proposed = build_outline(_keep_objective_ids(base.get("sections") or [], sections), units, new_target, brief_of(k).practice, fit=fit)
    changes = diff(base, proposed, target, new_target)
    proposal = None
    if changes:
        ops = jsonpatch.make_patch({"targetMinutes": target, "sections": base.get("sections") or []},
                                   {"targetMinutes": new_target, "sections": proposed["sections"]}).patch
        proposal = {"base": base, "baseTarget": target, "outline": proposed, "targetMinutes": new_target, "ops": ops, "changes": changes}
    m = one(t.plan_messages.insert().values(orgId=k["orgId"], kitId=k["id"], role="assistant", text=reply if changes else f"{reply} (kế hoạch không đổi)",
                                            proposal=proposal, status="proposed" if proposal else None,
                                            createdAt=func.clock_timestamp()).returning(t.plan_messages))
    return _message(m)


def _proposal(k: dict, message_id: str) -> dict:
    m = must(one(select(t.plan_messages).where(_m.id == message_id, _m.kitId == k["id"])), "Đề xuất")
    if m["status"] != "proposed":
        raise AppError(409, "not_proposed", "Đề xuất này đã được áp dụng hoặc bỏ qua")
    return m


def apply(k: dict, message_id: str) -> dict:
    """Áp JSON Patch của đề xuất lên kế hoạch hiện tại; kế hoạch đã đổi từ lúc đề xuất thì báo 409"""
    m = _proposal(k, message_id)
    p = m["proposal"]
    current = _plan_state(k)
    if current != _base_of(p):
        raise AppError(409, "stale_proposal", "Kế hoạch đã đổi sau khi AI đề xuất. Gửi lại lệnh để AI đề xuất trên bản mới.")
    patched = jsonpatch.apply_patch(current, p["ops"])
    outline = {**p["outline"], "sections": patched["sections"]}
    patch_kit(k["id"], details={"outline": outline, "targetMinutes": patched["targetMinutes"]})
    db().execute(update(t.plan_messages).where(_m.id == m["id"]).values(status="applied"))
    return outline


def discard(k: dict, message_id: str) -> None:
    m = _proposal(k, message_id)
    db().execute(update(t.plan_messages).where(_m.id == m["id"]).values(status="discarded"))


def answer_clarify(k: dict, answers: dict[str, str], skip: bool) -> dict:
    """Trả lời câu hỏi lại: thời lượng → targetMinutes, đối tượng → audience, trình độ / trọng tâm → ghi vào brief"""
    d = k["details"] or {}
    c = d.get("clarify") or {"questions": [], "answers": {}}
    merged = {**(c.get("answers") or {}), **{q: v.strip() for q, v in answers.items() if v.strip()}}
    extra: dict = {"clarify": {**c, "answers": merged, "done": True if skip else c.get("done", False) or len(merged) >= len(c["questions"])}}
    notes = []
    for q in c["questions"]:
        v = merged.get(q["id"])
        if not v:
            continue
        if q["field"] == "targetMinutes" and plan_ai.minutes_of(v):
            extra["targetMinutes"] = plan_ai.minutes_of(v)
        elif q["field"] == "audience":
            extra["audience"] = v
        else:
            notes.append(f"{q['q']} {v}")
    if notes:
        extra["notes"] = notes
    patch_kit(k["id"], details=extra)
    return extra
