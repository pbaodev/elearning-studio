"""Migration 0006: Bài đọc cũ (qr, {lessons, quiz}) → item text {blocks} + Quiz lesson_quiz riêng; góp ý lesson:<id> → block:<id>."""
import importlib.util
import json
from pathlib import Path

import sqlalchemy as sa
from helpers import kit_by

from app.shared.db import unit_of_work

_spec = importlib.util.spec_from_file_location("m0006", Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0006_item_schema.py")
m0006 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m0006)  # type: ignore[union-attr]

LEGACY = {
    "lessons": [
        {"id": "p1", "kind": "lesson", "title": "Phần một", "blocks": [{"id": "b1", "t": "para", "p": "Một"}]},
        {"id": "p2", "kind": "lesson", "title": "Phần hai", "blocks": [{"id": "b2", "t": "para", "p": "Hai"}]},
        {"id": "quiz", "kind": "quiz", "title": "Bài kiểm tra"},
    ],
    "quiz": {"mode": "practice", "passScore": 70, "questions": [{"id": "q1", "type": "mc", "q": "?", "choices": [{"t": "a", "ok": True}], "approved": True}]},
    "plan": {"type": "qr", "title": "Bài đọc cũ"},
}


class _Rollback(Exception):
    pass


def test_blocks_merge_parts_with_headings():
    blocks, first = m0006._blocks(LEGACY)
    assert [b.get("h") or b.get("p") for b in blocks] == ["Phần một", "Một", "Phần hai", "Hai"]
    assert first == {"p1": blocks[0]["id"], "p2": blocks[2]["id"]}
    single, _ = m0006._blocks({"lessons": [LEGACY["lessons"][0]]})
    assert [b["id"] for b in single] == ["b1"]  # Bài đọc một phần: không thêm tiêu đề
    assert set(m0006._text_content(LEGACY, blocks)) == {"blocks", "plan"}


def test_legacy_reading_is_split_into_text_and_lesson_quiz(ctx):
    k = ctx.author("GET", f"/api/kits/{kit_by(ctx.author, 'Docker')['id']}").body
    lesson = k["lessons"][0]
    try:
        with unit_of_work() as c:
            row = c.execute(sa.text("""INSERT INTO artifacts (org_id, kit_id, lesson_id, ord, type, title, summary, content, status, published_version, img)
                                       VALUES (:org, :kit, :l, 0, 'qr', 'Bài đọc cũ', '', :c, 'published', 1, 'desk') RETURNING *"""),
                            {"org": ctx.ids.orgId, "kit": k["id"], "l": lesson["id"], "c": json.dumps(LEGACY)}).mappings().one()
            c.execute(sa.text("INSERT INTO artifact_versions (artifact_id, version, title, summary, content, note) VALUES (:id, 1, 'Bài đọc cũ', '', :c, 'x')"),
                      {"id": row["id"], "c": json.dumps(LEGACY)})
            c.execute(sa.text("INSERT INTO review_comments (org_id, kit_id, artifact_id, anchor, author_id, body) VALUES (:o, :k, :a, :an, :u, 'Góp ý')"),
                      {"o": ctx.ids.orgId, "k": k["id"], "a": row["id"], "an": json.dumps({"key": "lesson:p2", "label": "Phần hai"}), "u": ctx.ids.reviewerId})
            m0006._split_reading(c, dict(row))
            text = c.execute(sa.text("SELECT type, content FROM artifacts WHERE id = :id"), {"id": row["id"]}).mappings().one()
            assert text["type"] == "text" and set(text["content"]) == {"blocks", "plan"}
            v1 = c.execute(sa.text("SELECT content FROM artifact_versions WHERE artifact_id = :id"), {"id": row["id"]}).scalar_one()
            assert "lessons" not in v1 and "quiz" not in v1 and len(v1["blocks"]) == 4
            anchor = c.execute(sa.text("SELECT anchor FROM review_comments WHERE artifact_id = :id"), {"id": row["id"]}).scalar_one()
            heading = next(b for b in text["content"]["blocks"] if b.get("h") == "Phần hai")
            assert anchor == {"key": f"block:{heading['id']}", "label": "Phần hai"}
            quiz = c.execute(sa.text("SELECT * FROM artifacts WHERE lesson_id = :l AND type = 'exam' AND ord = 1"), {"l": lesson["id"]}).mappings().one()
            assert quiz["role"] == "lesson_quiz" and quiz["published_version"] == 1 and quiz["content"]["quiz"]["questions"]
            raise _Rollback
    except _Rollback:
        pass
