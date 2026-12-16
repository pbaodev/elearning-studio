"""Learning Item theo đúng schema của từng loại, metadata item, release chụp cả cấu trúc khóa.

- Bài đọc: type qr → text, nội dung {lessons: [...]} → {blocks: [...]}. Bài đọc cũ có nhiều phần thì mỗi phần sau phần đầu
  mở bằng một khối tiêu đề, không mất nội dung. Áp dụng cho bản nháp và mọi phiên bản đã xuất bản.
- Bài kiểm tra lồng trong Bài đọc (content.quiz) tách thành một Quiz (type exam, role lesson_quiz) đứng ngay sau Bài đọc
  trong cùng bài; Bài đọc đã xuất bản thì Quiz cũng có phiên bản 1 với đúng bộ câu đã xuất bản.
- Góp ý gắn với "lesson:<id>" trong Bài đọc chuyển sang "block:<id>" (khối đầu của phần đó).
- artifacts thêm role, required, objective_ids, knowledge_refs, duration_minutes; role mặc định theo loại và bài.
- lessons.objectives: chuỗi → {id, text}.
- course_releases.items ({itemId: version}) → snapshot (cấu trúc khóa) + changes. Release cũ không có cấu trúc nên bị xóa
  (chỉ có trên dữ liệu thử của Phase 1).
- lms_exports thêm snapshot.
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op

revision = "0006_item_schema"
down_revision = "0005_lessons"


def _uid(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


def _blocks(content: dict) -> tuple[list[dict], dict[str, str]]:
    """Gộp các phần của Bài đọc cũ thành một danh sách khối; trả kèm {id phần cũ: id khối đầu của phần}"""
    parts = [x for x in content.get("lessons") or [] if x.get("kind", "lesson") == "lesson"]
    out: list[dict] = []
    first_block: dict[str, str] = {}
    for i, part in enumerate(parts):
        blocks = list(part.get("blocks") or [])
        if i > 0 or len(parts) > 1:
            head = {"id": _uid("b"), "t": "heading", "h": part.get("title") or "", "p": ""}
            blocks = [head, *blocks]
        if blocks and part.get("id"):
            first_block[part["id"]] = blocks[0]["id"]
        out.extend(blocks)
    return out, first_block


def _text_content(content: dict, blocks: list[dict] | None = None) -> dict:
    blocks = _blocks(content)[0] if blocks is None else blocks
    plan = content.get("plan")
    return {"blocks": blocks, **({"plan": {**plan, "type": "text"}} if plan else {})}


def _has_quiz(content: dict) -> bool:
    return bool((content.get("quiz") or {}).get("questions"))


def _quiz_content(title: str, quiz: dict) -> dict:
    return {"quiz": quiz, "plan": {"type": "exam", "title": title, "summary": ""}}


def _split_reading(c: sa.Connection, a: dict) -> None:
    content = a["content"] or {}
    blocks, first_block = _blocks(content)
    c.execute(sa.text("UPDATE artifacts SET type = 'text', content = :c WHERE id = :id"), {"c": json.dumps(_text_content(content, blocks)), "id": a["id"]})
    versions = c.execute(sa.text("SELECT version, title, summary, content, source_versions, note, published_by FROM artifact_versions WHERE artifact_id = :id ORDER BY version"),
                         {"id": a["id"]}).mappings().all()
    for v in versions:
        c.execute(sa.text("UPDATE artifact_versions SET content = :c WHERE artifact_id = :id AND version = :v"),
                  {"c": json.dumps(_text_content(v["content"] or {})), "id": a["id"], "v": v["version"]})
    # góp ý theo phần → theo khối đầu của phần
    for r in c.execute(sa.text("SELECT id, anchor FROM review_comments WHERE artifact_id = :id AND anchor->>'key' LIKE 'lesson:%'"), {"id": a["id"]}).mappings():
        part = r["anchor"]["key"].split(":", 1)[1]
        block = first_block.get(part)
        anchor = {"key": f"block:{block}", "label": r["anchor"].get("label") or ""} if block else None
        c.execute(sa.text("UPDATE review_comments SET anchor = :a WHERE id = :id"), {"a": json.dumps(anchor) if anchor else None, "id": r["id"]})
    published_quiz = next((v["content"]["quiz"] for v in reversed(versions) if v["version"] == a["published_version"] and _has_quiz(v["content"] or {})), None)
    if not _has_quiz(content) and not published_quiz:
        return
    title = f"Kiểm tra: {a['title']}"
    quiz = content.get("quiz") if _has_quiz(content) else published_quiz
    c.execute(sa.text("UPDATE artifacts SET ord = ord + 1 WHERE lesson_id = :l AND ord > :o"), {"l": a["lesson_id"], "o": a["ord"]})
    pv = 1 if published_quiz else None
    row = c.execute(sa.text("""INSERT INTO artifacts (org_id, kit_id, lesson_id, ord, type, title, summary, content, status, published_version, img, role)
                               VALUES (:org, :kit, :lesson, :ord, 'exam', :title, '', :content, :status, :pv, 'desk', 'lesson_quiz') RETURNING id"""),
                    {"org": a["org_id"], "kit": a["kit_id"], "lesson": a["lesson_id"], "ord": a["ord"] + 1, "title": title,
                     "content": json.dumps(_quiz_content(title, quiz)), "status": "published" if pv else "draft", "pv": pv}).mappings().one()
    if published_quiz:
        c.execute(sa.text("INSERT INTO artifact_versions (artifact_id, version, title, summary, content, note) VALUES (:id, 1, :t, '', :c, 'Tách từ Bài đọc')"),
                  {"id": row["id"], "t": title, "c": json.dumps(_quiz_content(title, published_quiz))})


def upgrade() -> None:
    op.execute("""
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS role text;
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS required boolean NOT NULL DEFAULT true;
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS objective_ids jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS knowledge_refs jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS duration_minutes integer;
    ALTER TABLE lms_exports ADD COLUMN IF NOT EXISTS snapshot jsonb;
    """)
    c = op.get_bind()
    readings = c.execute(sa.text("SELECT * FROM artifacts WHERE type = 'qr'")).mappings().all()
    for a in readings:
        _split_reading(c, dict(a))
    op.execute("""
    UPDATE artifacts a SET role = CASE
        WHEN a.type = 'exam' AND l.kind = 'assessment' THEN 'final_assessment'
        WHEN a.type = 'exam' THEN 'lesson_quiz'
        WHEN a.type IN ('scenario', 'guide') THEN 'practice'
        ELSE 'instruction' END
      FROM lessons l WHERE l.id = a.lesson_id AND a.role IS NULL;
    UPDATE lessons SET objectives = (
        SELECT coalesce(jsonb_agg(jsonb_build_object('id', 'o' || substr(md5(lessons.id || x.ord::text), 1, 10), 'text', x.v #>> '{}')), '[]'::jsonb)
          FROM jsonb_array_elements(lessons.objectives) WITH ORDINALITY AS x(v, ord))
      WHERE jsonb_typeof(objectives -> 0) = 'string';
    DELETE FROM course_releases;
    ALTER TABLE course_releases RENAME COLUMN items TO snapshot;
    ALTER TABLE course_releases ADD COLUMN IF NOT EXISTS changes jsonb NOT NULL DEFAULT '[]'::jsonb;
    """)


def downgrade() -> None:
    raise NotImplementedError("Không hạ cấp được: Bài đọc cũ và Quiz đã tách không ghép lại tự động")
