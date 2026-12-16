"""Question Bank: câu hỏi thành dòng riêng để dùng lại giữa các đề.

- questions: mỗi câu một dòng, phạm vi công ty, gắn khóa (kit_id) và đề gốc (origin_id). body là toàn bộ câu
  (đề bài, lựa chọn, đáp án, giải thích); type / level / approved tách cột để lọc và rút theo ma trận.
  Nội dung đề (artifacts.content.quiz.questions) vẫn là bản chụp của đề, được version cùng đề; mỗi câu trong đề mang bankId.
"""
from alembic import op

revision = "0009_question_bank"
down_revision = "0008_plan_workspace"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS questions (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      kit_id text REFERENCES kits(id) ON DELETE SET NULL,
      lesson_id text REFERENCES lessons(id) ON DELETE SET NULL,
      origin_id text REFERENCES artifacts(id) ON DELETE SET NULL,
      type text NOT NULL,
      level integer NOT NULL DEFAULT 1,
      q text NOT NULL DEFAULT '',
      body jsonb NOT NULL,
      objective_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
      unit_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
      src text,
      approved boolean NOT NULL DEFAULT false,
      status text NOT NULL DEFAULT 'active',
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS questions_org_kit ON questions (org_id, kit_id, status);
    CREATE INDEX IF NOT EXISTS questions_origin ON questions (origin_id);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS questions;")
