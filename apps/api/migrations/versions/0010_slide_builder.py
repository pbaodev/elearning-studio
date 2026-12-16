"""AI Slide Builder độc lập: bộ slide không cần khóa, theme, brand kit, chat của Slide Workspace.

- brand_kits: nhận diện của công ty (màu nhấn, bộ font, logo, chữ chân slide); một bộ mặc định.
- themes: theme công ty tự tạo (màu nhấn, bộ font, màu nền slide). Theme dựng sẵn nằm trong code (slides/themes.py).
- presentations: bộ slide độc lập. theme_id là khóa theme (dựng sẵn hoặc id dòng themes); brief = yêu cầu tạo (prompt, đối tượng,
  số slide, tài liệu nguồn); outline = dàn ý duyệt trước khi soạn; content = {slides}; rev tăng mỗi lần ghi để phát hiện ghi chồng.
- presentation_messages: chat của Slide Workspace; tin trả lời có thể kèm đề xuất (proposal) chỉ ghi khi bấm Áp dụng.
Slide item trong khóa chép bản chụp slide và ghi presentationId + presentationRev để biết bản gốc đã đổi.
"""
from alembic import op

revision = "0010_slide_builder"
down_revision = "0009_question_bank"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS brand_kits (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      name text NOT NULL,
      accent text NOT NULL,
      font text NOT NULL DEFAULT 'classic',
      logo text,
      footer text NOT NULL DEFAULT '',
      is_default boolean NOT NULL DEFAULT false,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS brand_kits_org ON brand_kits (org_id);
    CREATE TABLE IF NOT EXISTS themes (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      name text NOT NULL,
      tokens jsonb NOT NULL,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS themes_org ON themes (org_id);
    CREATE TABLE IF NOT EXISTS presentations (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      created_by text REFERENCES users(id),
      title text NOT NULL,
      theme_id text NOT NULL DEFAULT 'classic',
      brand_kit_id text REFERENCES brand_kits(id) ON DELETE SET NULL,
      brief jsonb NOT NULL DEFAULT '{}'::jsonb,
      outline jsonb NOT NULL DEFAULT '[]'::jsonb,
      content jsonb NOT NULL DEFAULT '{"slides": []}'::jsonb,
      status text NOT NULL DEFAULT 'outline',
      job_id text,
      rev integer NOT NULL DEFAULT 1,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS presentations_org ON presentations (org_id, updated_at DESC);
    CREATE TABLE IF NOT EXISTS presentation_messages (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      presentation_id text NOT NULL REFERENCES presentations(id) ON DELETE CASCADE,
      role text NOT NULL,
      text text NOT NULL,
      proposal jsonb,
      status text,
      created_by text REFERENCES users(id),
      created_at timestamptz NOT NULL DEFAULT clock_timestamp()
    );
    CREATE INDEX IF NOT EXISTS presentation_messages_p ON presentation_messages (presentation_id, created_at);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS presentation_messages; DROP TABLE IF EXISTS presentations; DROP TABLE IF EXISTS themes; DROP TABLE IF EXISTS brand_kits;")
