"""Slide Workspace: chat là lệnh, bộ slide là nguồn sự thật. Mỗi lệnh tạo một đề xuất (các thao tác + danh sách thay đổi);
chỉ ghi khi bấm Áp dụng. Bộ slide đã đổi sau khi đề xuất (rev khác) thì đề xuất cũ là "stale" và áp dụng bị từ chối."""
from sqlalchemy import select, update

from app.modules.courses.service import gather
from app.modules.slides import ai
from app.modules.slides.deck_ops import apply_ops
from app.modules.slides.service import get_presentation, write
from app.shared import tables as t
from app.shared.auth import AuthUser
from app.shared.db import many, one
from app.shared.errors import AppError, bad_request, must
from app.shared.http import js_time

_m = t.presentation_messages.c
MAX_MESSAGES = 100


def message_dto(m: dict, rev: int) -> dict:
    status = m["status"]
    if status == "proposed" and (m["proposal"] or {}).get("baseRev") != rev:
        status = "stale"
    return {"id": m["id"], "role": m["role"], "text": m["text"], "status": status,
            "changes": (m["proposal"] or {}).get("changes"), "at": js_time(m["createdAt"])}


def list_messages(org_id: str, pid: str) -> list[dict]:
    p = get_presentation(org_id, pid)
    rows = many(select(t.presentation_messages).where(_m.presentationId == pid).order_by(_m.createdAt.desc()).limit(MAX_MESSAGES))
    return [message_dto(m, p["rev"]) for m in reversed(rows)]


def _add(pid: str, role: str, text_: str, u: AuthUser | None = None, proposal: dict | None = None, status: str | None = None) -> dict:
    return one(t.presentation_messages.insert().values(presentationId=pid, role=role, text=text_, proposal=proposal, status=status,
                                                        createdBy=u.id if u else None).returning(t.presentation_messages))


def run_command(u: AuthUser, pid: str, text_: str) -> list[dict]:
    """Lệnh → tin của người soạn + tin trả lời (kèm đề xuất nếu có thay đổi). Trả về hai tin mới"""
    p = get_presentation(u.org_id, pid)
    if p["status"] != "ready":
        raise bad_request("Bộ slide chưa soạn xong")
    slides = p["content"]["slides"]
    mine = _add(pid, "user", text_, u)
    brief = p["brief"] or {}
    hits = gather(u.org_id, brief.get("sourceIds") or [], [text_], 4, 6)
    r = ai.command_ops(u.org_id, brief, slides, text_, hits)
    _, changes = apply_ops(slides, r["ops"])
    proposal = {"baseRev": p["rev"], "ops": r["ops"], "changes": changes} if changes else None
    reply = _add(pid, "assistant", r["reply"] if changes or not r["ops"] else "Lệnh không tạo thay đổi nào trên bộ slide.", None, proposal, "proposed" if proposal else None)
    return [message_dto(mine, p["rev"]), message_dto(reply, p["rev"])]


def decide(u: AuthUser, pid: str, mid: str, apply: bool) -> dict:
    """Áp dụng / bỏ một đề xuất. Áp dụng trả về bộ slide mới"""
    p = get_presentation(u.org_id, pid)
    m = must(one(select(t.presentation_messages).where(_m.id == mid, _m.presentationId == pid)), "Đề xuất")
    if m["status"] != "proposed" or not m["proposal"]:
        raise bad_request("Đề xuất này đã được xử lý")
    if not apply:
        one(update(t.presentation_messages).where(_m.id == mid).values(status="discarded").returning(_m.id))
        return {"ok": True}
    if m["proposal"]["baseRev"] != p["rev"]:
        raise AppError(409, "stale_proposal", "Bộ slide đã đổi sau khi đề xuất, hãy ra lệnh lại")
    slides, _ = apply_ops(p["content"]["slides"], m["proposal"]["ops"])
    p2 = write(p, content={**p["content"], "slides": slides})
    one(update(t.presentation_messages).where(_m.id == mid).values(status="applied").returning(_m.id))
    return p2
