"""Document Understanding: pipeline từng bước, cây cấu trúc, đoạn có trang, tìm kiếm lai, đơn vị kiến thức.

- sources: hash (chặn tải trùng), pages, pipeline (trạng thái từng bước), summary/keywords/outline (tóm tắt tài liệu, từng mục).
- doc_pages: kết quả đọc từng trang (điểm khôi phục: thử lại chỉ đọc tiếp các trang chưa xong).
- doc_nodes: cây cấu trúc (tiêu đề, đoạn, bảng, danh sách) có trang bắt đầu / kết thúc.
- source_chunks: thêm đường dẫn mục, trang, số token, tsv (tìm theo từ khóa, bỏ dấu) cho tìm kiếm lai.
- knowledge_units, knowledge_conflicts: đơn vị kiến thức có trích dẫn đã kiểm, nhóm trùng, mâu thuẫn giữa các nguồn.
"""
from alembic import op

revision = "0007_documents"
down_revision = "0006_item_schema"


def upgrade() -> None:
    op.execute("""
    CREATE EXTENSION IF NOT EXISTS unaccent;
    CREATE OR REPLACE FUNCTION f_unaccent(text) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
      AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$;

    ALTER TABLE sources ADD COLUMN IF NOT EXISTS hash text;
    ALTER TABLE sources ADD COLUMN IF NOT EXISTS pages integer;
    ALTER TABLE sources ADD COLUMN IF NOT EXISTS pipeline jsonb NOT NULL DEFAULT '{}'::jsonb;
    ALTER TABLE sources ADD COLUMN IF NOT EXISTS summary text NOT NULL DEFAULT '';
    ALTER TABLE sources ADD COLUMN IF NOT EXISTS keywords jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE sources ADD COLUMN IF NOT EXISTS outline jsonb NOT NULL DEFAULT '[]'::jsonb;
    CREATE INDEX IF NOT EXISTS sources_hash ON sources (org_id, hash);

    CREATE TABLE IF NOT EXISTS doc_pages (
      source_id text NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
      version integer NOT NULL,
      page integer NOT NULL,
      elements jsonb NOT NULL DEFAULT '[]'::jsonb,
      ocr boolean NOT NULL DEFAULT false,
      PRIMARY KEY (source_id, version, page)
    );

    CREATE TABLE IF NOT EXISTS doc_nodes (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      source_id text NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
      version integer NOT NULL,
      ord integer NOT NULL,
      parent_id text,
      kind text NOT NULL,
      level integer NOT NULL DEFAULT 0,
      text text NOT NULL,
      page_start integer,
      page_end integer,
      path jsonb NOT NULL DEFAULT '[]'::jsonb,
      meta jsonb NOT NULL DEFAULT '{}'::jsonb
    );
    CREATE INDEX IF NOT EXISTS doc_nodes_source ON doc_nodes (source_id, version, ord);

    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS section_path jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS page_start integer;
    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS page_end integer;
    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS tokens integer NOT NULL DEFAULT 0;
    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS has_table boolean NOT NULL DEFAULT false;
    -- [[vị trí ký tự, trang đầu, trang cuối], ...] của từng phần trong đoạn: trích dẫn lấy đúng trang của câu được trích
    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS spans jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE source_chunks ADD COLUMN IF NOT EXISTS tsv tsvector
      GENERATED ALWAYS AS (to_tsvector('simple', f_unaccent(section || ' ' || text))) STORED;
    CREATE INDEX IF NOT EXISTS source_chunks_tsv ON source_chunks USING gin (tsv);
    CREATE INDEX IF NOT EXISTS source_chunks_source ON source_chunks (source_id, version, ord);

    CREATE TABLE IF NOT EXISTS knowledge_units (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      source_id text NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
      version integer NOT NULL,
      chunk_id text REFERENCES source_chunks(id) ON DELETE CASCADE,
      kind text NOT NULL,
      title text NOT NULL,
      body text NOT NULL,
      quote text NOT NULL,
      section text NOT NULL DEFAULT '',
      page_start integer,
      page_end integer,
      cluster_id text,
      status text NOT NULL DEFAULT 'active',
      embedding vector(1536),
      created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS knowledge_units_source ON knowledge_units (source_id, version);
    CREATE INDEX IF NOT EXISTS knowledge_units_org ON knowledge_units (org_id);

    CREATE TABLE IF NOT EXISTS knowledge_conflicts (
      id text PRIMARY KEY DEFAULT gen_random_uuid()::text,
      org_id text NOT NULL REFERENCES orgs(id),
      unit_a text NOT NULL REFERENCES knowledge_units(id) ON DELETE CASCADE,
      unit_b text NOT NULL REFERENCES knowledge_units(id) ON DELETE CASCADE,
      note text NOT NULL DEFAULT '',
      status text NOT NULL DEFAULT 'open',
      resolution text,
      resolved_by text REFERENCES users(id),
      resolved_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE (unit_a, unit_b)
    );
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE IF EXISTS knowledge_conflicts; DROP TABLE IF EXISTS knowledge_units; DROP TABLE IF EXISTS doc_nodes; DROP TABLE IF EXISTS doc_pages;
    ALTER TABLE source_chunks DROP COLUMN IF EXISTS tsv, DROP COLUMN IF EXISTS spans, DROP COLUMN IF EXISTS has_table, DROP COLUMN IF EXISTS tokens,
      DROP COLUMN IF EXISTS page_end, DROP COLUMN IF EXISTS page_start, DROP COLUMN IF EXISTS section_path;
    ALTER TABLE sources DROP COLUMN IF EXISTS outline, DROP COLUMN IF EXISTS keywords, DROP COLUMN IF EXISTS summary,
      DROP COLUMN IF EXISTS pipeline, DROP COLUMN IF EXISTS pages, DROP COLUMN IF EXISTS hash;
    """)
