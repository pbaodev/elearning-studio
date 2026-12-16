"""Course → Lesson → Learning Item: bảng lessons, course_releases; artifacts thuộc một bài và có thứ tự.
Bỏ Nội dung (master): dữ liệu cũ là bản demo, chạy `npm run reset` để tạo lại dữ liệu mẫu theo cấu trúc mới."""
from alembic import op

revision = "0005_lessons"
down_revision = "0004_notification_grouping"


def upgrade() -> None:
    op.execute("""
    CREATE TABLE IF NOT EXISTS lessons (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      kit_id text NOT NULL REFERENCES kits(id) ON DELETE CASCADE,
      ord integer NOT NULL DEFAULT 0,
      kind text NOT NULL DEFAULT 'lesson',
      title text NOT NULL,
      summary text NOT NULL DEFAULT '',
      objectives jsonb NOT NULL DEFAULT '[]'::jsonb,
      created_at timestamptz NOT NULL DEFAULT now(),
      updated_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS lessons_kit ON lessons (kit_id, ord);
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS lesson_id text REFERENCES lessons(id) ON DELETE CASCADE;
    ALTER TABLE artifacts ADD COLUMN IF NOT EXISTS ord integer NOT NULL DEFAULT 0;
    CREATE INDEX IF NOT EXISTS artifacts_lesson ON artifacts (lesson_id, ord);
    CREATE TABLE IF NOT EXISTS course_releases (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      kit_id text NOT NULL REFERENCES kits(id) ON DELETE CASCADE,
      version integer NOT NULL,
      items jsonb NOT NULL,
      note text NOT NULL DEFAULT '',
      created_by text REFERENCES users(id),
      created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS course_releases_kit ON course_releases (kit_id, version);
    DELETE FROM artifacts WHERE type = 'master';
    """)
