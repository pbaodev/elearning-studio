"""Course Generation + Plan workspace: bài gắn đơn vị kiến thức, lịch sử lệnh chat và đề xuất thay đổi kế hoạch.

- lessons.unit_ids: các knowledge unit làm căn cứ của bài (item trong bài chỉ soạn từ các unit / đoạn này).
- plan_messages: tin nhắn của Plan workspace. Tin của AI mang đề xuất (kế hoạch mới + JSON Patch so với kế hoạch gốc),
  trạng thái proposed / applied / discarded / stale.
"""
from alembic import op

revision = "0008_plan_workspace"
down_revision = "0007_documents"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE lessons ADD COLUMN IF NOT EXISTS unit_ids jsonb NOT NULL DEFAULT '[]'::jsonb;
    CREATE TABLE IF NOT EXISTS plan_messages (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      kit_id text NOT NULL REFERENCES kits(id) ON DELETE CASCADE,
      role text NOT NULL,
      text text NOT NULL,
      proposal jsonb,
      status text,
      created_by text REFERENCES users(id),
      created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS plan_messages_kit ON plan_messages (kit_id, created_at);
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS plan_messages; ALTER TABLE lessons DROP COLUMN IF EXISTS unit_ids;")
