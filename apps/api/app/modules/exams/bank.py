"""Question Bank: mỗi câu hỏi một dòng `questions`, dùng lại được giữa các đề.

Nội dung đề (content.quiz.questions) vẫn là bản chụp câu của đề, được version và xuất bản cùng đề; mỗi câu mang `bankId`.
- Lưu đề → đồng bộ (`sync_exam`): câu chưa có bankId thành dòng mới (đề này là đề gốc); câu của đề gốc cập nhật dòng;
  câu lấy từ đề khác mà bị sửa nội dung thì tách thành dòng mới (đề khác không bị đổi theo); câu bị xóa khỏi đề gốc
  thì dòng chuyển `archived` (không hiện trong ngân hàng, đề đang dùng vẫn giữ bản chụp).
- Thêm câu từ ngân hàng vào đề (`import_questions`): chép bản chụp, giữ bankId → một câu nằm trong nhiều đề.
- Đề rút từ ngân hàng (`bank_pool`): lấy câu đã duyệt của khóa theo từng ô ma trận, AI chỉ soạn phần còn thiếu.
"""
from sqlalchemy import func, select, true, update

from app.shared import tables as t
from app.shared.db import db, many, one
from app.shared.ids import uid

_q = t.questions.c
LOCAL_KEYS = ("bankId", "approved", "id")  # khác nhau giữa các đề dùng chung một câu, không tính là sửa nội dung
MAX_LIST = 300


def _body(q: dict) -> dict:
    return {k: v for k, v in q.items() if k != "bankId"}


def _same(a: dict, b: dict) -> bool:
    return {k: v for k, v in a.items() if k not in LOCAL_KEYS} == {k: v for k, v in b.items() if k not in LOCAL_KEYS}


def _values(a: dict, q: dict) -> dict:
    ref = q.get("srcRef") or {}
    return {"orgId": a["orgId"], "kitId": a["kitId"], "lessonId": a["lessonId"], "type": str(q.get("type") or "mc"), "level": int(q.get("level") or 1),
            "q": str(q.get("q") or "")[:2000], "body": _body(q), "objectiveIds": q.get("objectiveIds") or a["objectiveIds"] or [],
            "unitIds": ref.get("unitIds") or q.get("unitIds") or [], "src": q.get("src") if isinstance(q.get("src"), str) else None,
            "approved": bool(q.get("approved"))}


def sync_exam(a: dict) -> list[dict] | None:
    """Đồng bộ câu của đề vào ngân hàng. Trả về danh sách câu mới (có bankId) nếu có câu được gán / đổi bankId"""
    quiz = (a["content"] or {}).get("quiz") if a["type"] == "exam" else None
    if not quiz:
        return None
    qs = quiz.get("questions") or []
    rows = {r["id"]: r for r in many(select(t.questions).where(_q.id.in_([q["bankId"] for q in qs if q.get("bankId")])))} if qs else {}
    # trình soạn tự lưu không nhận lại bankId: câu của đề gốc nhận ra theo id câu
    own = {r["body"].get("id"): r for r in many(select(t.questions).where(_q.originId == a["id"]).order_by(_q.createdAt))}
    out, changed, kept = [], False, set()
    for q in qs:
        row = rows.get(q.get("bankId") or "")
        if not row and q.get("id") in own and own[q["id"]]["id"] not in kept:
            row = own[q["id"]]
            q = {**q, "bankId": row["id"]}
            changed = True
        if row and row["orgId"] == a["orgId"] and row["originId"] == a["id"]:
            db().execute(update(t.questions).where(_q.id == row["id"]).values(**_values(a, q), status="active", updatedAt=t.func_now()))
            kept.add(row["id"])
            out.append(q)
            continue
        if row and row["orgId"] == a["orgId"] and _same(row["body"], q):
            out.append(q)  # câu dùng chung, không sửa nội dung
            continue
        # câu mới, hoặc câu dùng chung bị sửa: thành dòng riêng của đề này
        bid = one(t.questions.insert().values(**_values(a, q), originId=a["id"]).returning(_q.id))["id"]
        kept.add(bid)
        out.append({**q, "bankId": bid})
        changed = True
    db().execute(update(t.questions).where(_q.originId == a["id"], _q.status == "active", _q.id.notin_(kept) if kept else true())
                 .values(status="archived", updatedAt=t.func_now()))
    return out if changed else None


def usage(org_id: str) -> dict[str, list[dict]]:
    """bankId → các đề đang chứa câu đó"""
    rows = many(select(t.artifacts.c.id, t.artifacts.c.title, t.artifacts.c.content).where(t.artifacts.c.orgId == org_id, t.artifacts.c.type == "exam"))
    out: dict[str, list[dict]] = {}
    for r in rows:
        for q in ((r["content"] or {}).get("quiz") or {}).get("questions") or []:
            if q.get("bankId"):
                out.setdefault(q["bankId"], []).append({"id": r["id"], "title": r["title"]})
    return out


def list_questions(org_id: str, kit_id: str | None = None, lesson_id: str | None = None, type_: str | None = None, level: int | None = None,
                   approved: bool | None = None, text_: str | None = None) -> list[dict]:
    w = [_q.orgId == org_id, _q.status == "active"]
    w += [_q.kitId == kit_id] if kit_id else []
    w += [_q.lessonId == lesson_id] if lesson_id else []
    w += [_q.type == type_] if type_ else []
    w += [_q.level == level] if level else []
    w += [_q.approved.is_(approved)] if approved is not None else []
    w += [func.f_unaccent(func.lower(_q.q)).contains(func.f_unaccent(func.lower(text_)))] if text_ else []
    rows = many(select(t.questions, t.kits.c.title.label("kitTitle"), t.lessons.c.title.label("lessonTitle"))
                .select_from(t.questions.outerjoin(t.kits, t.kits.c.id == _q.kitId).outerjoin(t.lessons, t.lessons.c.id == _q.lessonId))
                .where(*w).order_by(_q.updatedAt.desc()).limit(MAX_LIST))
    used = usage(org_id)
    return [{"id": r["id"], "type": r["type"], "level": r["level"], "q": r["q"], "approved": r["approved"], "kitId": r["kitId"], "kitTitle": r["kitTitle"],
             "lessonId": r["lessonId"], "lessonTitle": r["lessonTitle"], "originId": r["originId"], "objectiveIds": r["objectiveIds"],
             "body": r["body"], "usedIn": used.get(r["id"], [])} for r in rows]


def _copy(row: dict, taken_ids: set[str]) -> dict:
    """bản chụp câu của ngân hàng để đặt vào một đề; đổi id câu nếu trùng id câu đã có trong đề"""
    body = dict(row["body"])
    if not body.get("id") or body["id"] in taken_ids:
        body["id"] = uid("q")
    taken_ids.add(body["id"])
    return {**body, "bankId": row["id"], "approved": row["approved"]}


def import_questions(org_id: str, questions: list[dict], bank_ids: list[str]) -> tuple[list[dict], int]:
    """Thêm câu từ ngân hàng vào danh sách câu của một đề; bỏ qua câu đề đã có. Trả về (danh sách mới, số câu thêm)"""
    have = {q.get("bankId") for q in questions}
    ids = [b for b in dict.fromkeys(bank_ids) if b not in have]
    rows = {r["id"]: r for r in many(select(t.questions).where(_q.orgId == org_id, _q.status == "active", _q.id.in_(ids)))} if ids else {}
    taken = {q.get("id") for q in questions}
    added = [_copy(rows[b], taken) for b in ids if b in rows]
    return [*questions, *added], len(added)


def bank_pool(org_id: str, kit_id: str, matrix: list[dict], reserve: int, exclude_origin: str) -> dict[str, list[dict]]:
    """Câu đã duyệt của khóa cho từng ô ma trận ("type:level" → bản chụp câu), tối đa count × reserve câu mỗi ô"""
    out: dict[str, list[dict]] = {}
    taken: set[str] = set()
    for c in matrix:
        rows = many(select(t.questions).where(_q.orgId == org_id, _q.kitId == kit_id, _q.status == "active", _q.approved.is_(True),
                                              _q.type == c["type"], _q.level == c["level"], _q.originId.is_distinct_from(exclude_origin))
                    .order_by(_q.createdAt).limit(c["count"] * reserve))
        out[f"{c['type']}:{c['level']}"] = [_copy(r, taken) for r in rows]
    return out
