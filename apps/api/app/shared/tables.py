"""Bảng CSDL (SQLAlchemy Core). Tên cột trong code viết camelCase (`key=`) để khớp dạng JSON API trả cho web."""
from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    Column,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR

EMBED_DIM = 1536
ROLES = ("admin", "author", "reviewer")
# Loại Learning Item, schema nội dung từng loại ở app/modules/courses/items.py.
# text = Bài đọc, deck = Slide, guide = Thực hành, exam = Quiz
ARTIFACT_TYPES = ("text", "deck", "scenario", "video", "guide", "exam")
LESSON_KINDS = ("lesson", "assessment")
REVIEW_STATUS = ("pending", "approved", "changes")

meta = MetaData()


def _id() -> Column:
    return Column("id", Text, primary_key=True, server_default=text("gen_random_uuid()::text"))


def _ts(name: str, key: str, nullable: bool = False, default: bool = True) -> Column:
    return Column(name, DateTime(timezone=True), key=key, nullable=nullable, server_default=text("now()") if default else None)


def _fk(name: str, key: str, target: str, nullable: bool = True, ondelete: str | None = None) -> Column:
    return Column(name, Text, ForeignKey(target, ondelete=ondelete), key=key, nullable=nullable)


orgs = Table(
    "orgs", meta, _id(),
    Column("name", Text, nullable=False),
    Column("ai_monthly_tokens", Integer, key="aiMonthlyTokens", nullable=False, server_default=text("2000000")),
    _ts("created_at", "createdAt"),
)

users = Table(
    "users", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("email", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("password_hash", Text, key="passwordHash"),
    # admin: quản lý người dùng, cài đặt, nhật ký và mọi khóa; author: soạn, mời review, xuất; reviewer: xem và góp ý khóa được mời
    Column("role", Text, nullable=False, server_default=text("'author'")),
    Column("title", Text, nullable=False, server_default=text("''")),
    Column("color", Text, nullable=False, server_default=text("'#8b88c9'")),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    _ts("created_at", "createdAt"),
)

sessions = Table(
    "sessions", meta,
    Column("token_hash", Text, key="tokenHash", primary_key=True),
    _fk("user_id", "userId", "users.id", nullable=False, ondelete="CASCADE"),
    _ts("expires_at", "expiresAt", default=False),
    _ts("created_at", "createdAt"),
)

skills = Table(
    "skills", meta,
    Column("id", Text, primary_key=True),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("name", Text, nullable=False),
    Column("group", Text, nullable=False, server_default=text("''")),
)

sources = Table(
    "sources", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("name", Text, nullable=False),
    Column("mime", Text, nullable=False),
    Column("version", Integer, nullable=False, server_default=text("1")),
    Column("text", Text, nullable=False, server_default=text("''")),
    Column("status", Text, nullable=False, server_default=text("'processing'")),
    Column("error", Text),
    Column("sensitive", Boolean, nullable=False, server_default=text("false")),
    _fk("uploaded_by", "uploadedBy", "users.id"),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
    Column("hash", Text),
    Column("pages", Integer),
    # trạng thái từng bước xử lý: {bước: {status, progress, error, ...}}, xem app/modules/sources/pipeline.py
    Column("pipeline", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("summary", Text, nullable=False, server_default=text("''")),
    Column("keywords", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("outline", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
)

doc_pages = Table(
    "doc_pages", meta,
    _fk("source_id", "sourceId", "sources.id", nullable=False, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    Column("page", Integer, nullable=False),
    Column("elements", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("ocr", Boolean, nullable=False, server_default=text("false")),
    PrimaryKeyConstraint("sourceId", "version", "page"),
)

doc_nodes = Table(
    "doc_nodes", meta, _id(),
    _fk("source_id", "sourceId", "sources.id", nullable=False, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    Column("ord", Integer, nullable=False),
    Column("parent_id", Text, key="parentId"),
    Column("kind", Text, nullable=False),
    Column("level", Integer, nullable=False, server_default=text("0")),
    Column("text", Text, nullable=False),
    Column("page_start", Integer, key="pageStart"),
    Column("page_end", Integer, key="pageEnd"),
    Column("path", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("meta", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
)

source_chunks = Table(
    "source_chunks", meta, _id(),
    _fk("source_id", "sourceId", "sources.id", nullable=False, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    Column("ord", Integer, nullable=False),
    Column("section", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("embedding", Vector(EMBED_DIM)),
    Column("section_path", JSONB, key="sectionPath", nullable=False, server_default=text("'[]'::jsonb")),
    Column("page_start", Integer, key="pageStart"),
    Column("page_end", Integer, key="pageEnd"),
    Column("tokens", Integer, nullable=False, server_default=text("0")),
    Column("has_table", Boolean, key="hasTable", nullable=False, server_default=text("false")),
    Column("spans", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("tsv", TSVECTOR, Computed("to_tsvector('simple', f_unaccent(section || ' ' || text))", persisted=True)),
)

knowledge_units = Table(
    "knowledge_units", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("source_id", "sourceId", "sources.id", nullable=False, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    _fk("chunk_id", "chunkId", "source_chunks.id", ondelete="CASCADE"),
    Column("kind", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("quote", Text, nullable=False),
    Column("section", Text, nullable=False, server_default=text("''")),
    Column("page_start", Integer, key="pageStart"),
    Column("page_end", Integer, key="pageEnd"),
    Column("cluster_id", Text, key="clusterId"),
    Column("status", Text, nullable=False, server_default=text("'active'")),
    Column("embedding", Vector(EMBED_DIM)),
    _ts("created_at", "createdAt"),
)

knowledge_conflicts = Table(
    "knowledge_conflicts", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("unit_a", "unitA", "knowledge_units.id", nullable=False, ondelete="CASCADE"),
    _fk("unit_b", "unitB", "knowledge_units.id", nullable=False, ondelete="CASCADE"),
    Column("note", Text, nullable=False, server_default=text("''")),
    Column("status", Text, nullable=False, server_default=text("'open'")),
    Column("resolution", Text),
    _fk("resolved_by", "resolvedBy", "users.id"),
    _ts("resolved_at", "resolvedAt", nullable=True, default=False),
    _ts("created_at", "createdAt"),
)

kits = Table(
    "kits", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("title", Text, nullable=False),
    Column("goal", Text, nullable=False, server_default=text("''")),
    # chi tiết: đối tượng, mục tiêu, chỉ số, kế hoạch tài liệu, dàn ý, giao diện, job đang chạy
    Column("details", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    _fk("skill_id", "skillId", "skills.id"),
    Column("level", Integer),
    Column("source_ids", JSONB, key="sourceIds", nullable=False, server_default=text("'[]'::jsonb")),
    Column("stage", Text, nullable=False, server_default=text("'details'")),
    Column("img", Text, nullable=False, server_default=text("'server'")),
    _fk("created_by", "createdBy", "users.id"),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

images = Table(
    "images", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("name", Text, nullable=False),
    Column("mime", Text, nullable=False),
    Column("size", Integer, nullable=False),
    Column("kind", Text, nullable=False),
    Column("prompt", Text),
    _fk("created_by", "createdBy", "users.id"),
    _ts("created_at", "createdAt"),
)

# Bài học của khóa (Course → Lesson → Learning Item). kind: lesson | assessment (bài kiểm tra cuối khóa, luôn ở cuối)
lessons = Table(
    "lessons", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    Column("ord", Integer, nullable=False, server_default=text("0")),
    Column("kind", Text, nullable=False, server_default=text("'lesson'")),
    Column("title", Text, nullable=False),
    Column("summary", Text, nullable=False, server_default=text("''")),
    # mục tiêu học của bài: [{id, text}]; item tham chiếu bằng id (artifacts.objective_ids)
    Column("objectives", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
    # knowledge unit làm căn cứ của bài (Plan workspace gán); item trong bài soạn từ các unit này
    Column("unit_ids", JSONB, key="unitIds", nullable=False, server_default=text("'[]'::jsonb")),
)

# Plan workspace: tin nhắn chat; tin của AI mang đề xuất thay đổi kế hoạch (proposal) chờ người soạn áp dụng
plan_messages = Table(
    "plan_messages", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    Column("role", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("proposal", JSONB),
    Column("status", Text),
    _fk("created_by", "createdBy", "users.id"),
    _ts("created_at", "createdAt"),
)

# Question Bank: mỗi câu hỏi một dòng, dùng lại được giữa các đề. Nội dung đề giữ bản chụp câu (mang bankId) để version cùng đề.
questions = Table(
    "questions", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", ondelete="SET NULL"),
    _fk("lesson_id", "lessonId", "lessons.id", ondelete="SET NULL"),
    _fk("origin_id", "originId", "artifacts.id", ondelete="SET NULL"),
    Column("type", Text, nullable=False),
    Column("level", Integer, nullable=False, server_default=text("1")),
    Column("q", Text, nullable=False, server_default=text("''")),
    Column("body", JSONB, nullable=False),
    Column("objective_ids", JSONB, key="objectiveIds", nullable=False, server_default=text("'[]'::jsonb")),
    Column("unit_ids", JSONB, key="unitIds", nullable=False, server_default=text("'[]'::jsonb")),
    Column("src", Text),
    Column("approved", Boolean, nullable=False, server_default=text("false")),
    Column("status", Text, nullable=False, server_default=text("'active'")),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

# AI Slide Builder: nhận diện công ty, theme tự tạo, bộ slide độc lập và chat của Slide Workspace (xem slides/)
brand_kits = Table(
    "brand_kits", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("name", Text, nullable=False),
    Column("accent", Text, nullable=False),
    Column("font", Text, nullable=False, server_default=text("'classic'")),
    Column("logo", Text),
    Column("footer", Text, nullable=False, server_default=text("''")),
    Column("is_default", Boolean, key="isDefault", nullable=False, server_default=text("false")),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

themes = Table(
    "themes", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    Column("name", Text, nullable=False),
    Column("tokens", JSONB, nullable=False),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

presentations = Table(
    "presentations", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("created_by", "createdBy", "users.id"),
    Column("title", Text, nullable=False),
    Column("theme_id", Text, key="themeId", nullable=False, server_default=text("'classic'")),
    _fk("brand_kit_id", "brandKitId", "brand_kits.id", ondelete="SET NULL"),
    Column("brief", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("outline", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("content", JSONB, nullable=False, server_default=text("""'{"slides": []}'::jsonb""")),
    Column("status", Text, nullable=False, server_default=text("'outline'")),
    Column("job_id", Text, key="jobId"),
    Column("rev", Integer, nullable=False, server_default=text("1")),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

presentation_messages = Table(
    "presentation_messages", meta, _id(),
    _fk("presentation_id", "presentationId", "presentations.id", nullable=False, ondelete="CASCADE"),
    Column("role", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("proposal", JSONB),
    Column("status", Text),
    _fk("created_by", "createdBy", "users.id"),
    _ts("created_at", "createdAt"),
)

# Learning Item: một đơn vị nội dung / hoạt động học trong một bài. lessonId trống: đề trong Kho đề (khóa ẩn).
# summary là mục đích (purpose) của item; role là mục đích sư phạm (items.ITEM_ROLES), khác với định dạng (type)
artifacts = Table(
    "artifacts", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    _fk("lesson_id", "lessonId", "lessons.id", ondelete="CASCADE"),
    Column("ord", Integer, nullable=False, server_default=text("0")),
    Column("type", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("summary", Text, nullable=False, server_default=text("''")),
    Column("content", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("status", Text, nullable=False, server_default=text("'draft'")),
    Column("published_version", Integer, key="publishedVersion"),
    Column("img", Text, nullable=False, server_default=text("'server'")),
    Column("role", Text),
    Column("required", Boolean, nullable=False, server_default=text("true")),
    # id mục tiêu của bài (lessons.objectives) mà item phục vụ
    Column("objective_ids", JSONB, key="objectiveIds", nullable=False, server_default=text("'[]'::jsonb")),
    # đoạn kiến thức item dựa vào: [{sourceId, chunkId, section, version}]; Phase 3 thay bằng nút Knowledge Map
    Column("knowledge_refs", JSONB, key="knowledgeRefs", nullable=False, server_default=text("'[]'::jsonb")),
    # thời lượng người soạn đặt; trống thì ước lượng từ nội dung
    Column("duration_minutes", Integer, key="durationMinutes"),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

artifact_versions = Table(
    "artifact_versions", meta,
    _fk("artifact_id", "artifactId", "artifacts.id", nullable=False, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    Column("title", Text, nullable=False),
    Column("summary", Text, nullable=False),
    Column("content", JSONB, nullable=False),
    # phiên bản tài liệu nguồn lúc xuất bản: { sourceId: version }
    Column("source_versions", JSONB, key="sourceVersions", nullable=False, server_default=text("'{}'::jsonb")),
    Column("note", Text, nullable=False, server_default=text("''")),
    _fk("published_by", "publishedBy", "users.id"),
    _ts("created_at", "createdAt"),
    PrimaryKeyConstraint("artifactId", "version"),
)

# Phiên bản cả khóa: ảnh chụp cấu trúc khóa (bài, thứ tự bài, item, thứ tự item, phiên bản nội dung của từng item)
# và các thay đổi so với phiên bản trước (releases.py)
course_releases = Table(
    "course_releases", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    Column("version", Integer, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("changes", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("note", Text, nullable=False, server_default=text("''")),
    _fk("created_by", "createdBy", "users.id"),
    _ts("created_at", "createdAt"),
)

jobs = Table(
    "jobs", meta, _id(),
    Column("org_id", Text, key="orgId", nullable=False),
    Column("kind", Text, nullable=False),
    Column("payload", JSONB, nullable=False),
    Column("status", Text, nullable=False, server_default=text("'queued'")),
    Column("progress", Integer, nullable=False, server_default=text("0")),
    Column("message", Text, nullable=False, server_default=text("''")),
    Column("result", JSONB),
    Column("error", Text),
    Column("attempts", Integer, nullable=False, server_default=text("0")),
    Column("created_by", Text, key="createdBy"),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

ai_usage = Table(
    "ai_usage", meta, _id(),
    Column("org_id", Text, key="orgId", nullable=False),
    Column("feature", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("input_tokens", Integer, key="inputTokens", nullable=False, server_default=text("0")),
    Column("output_tokens", Integer, key="outputTokens", nullable=False, server_default=text("0")),
    _ts("created_at", "createdAt"),
)

audit_logs = Table(
    "audit_logs", meta, _id(),
    Column("org_id", Text, key="orgId", nullable=False),
    Column("user_id", Text, key="userId"),
    Column("action", Text, nullable=False),
    Column("target", Text, nullable=False, server_default=text("''")),
    Column("meta", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    _ts("created_at", "createdAt"),
)

# Mời review: mỗi người review một dòng. pending → approved | changes; người soạn gửi lại thì về pending, round tăng
kit_reviews = Table(
    "kit_reviews", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    _fk("reviewer_id", "reviewerId", "users.id", nullable=False, ondelete="CASCADE"),
    _fk("invited_by", "invitedBy", "users.id"),
    Column("message", Text, nullable=False, server_default=text("''")),
    _ts("due", "due", nullable=True, default=False),
    Column("status", Text, nullable=False, server_default=text("'pending'")),
    Column("round", Integer, nullable=False, server_default=text("1")),
    Column("decision_note", Text, key="decisionNote", nullable=False, server_default=text("''")),
    _ts("decided_at", "decidedAt", nullable=True, default=False),
    # đã gửi nhắc hạn cho vòng review hiện tại chưa
    _ts("reminded_at", "remindedAt", nullable=True, default=False),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
)

# Góp ý: gắn với khóa, có thể gắn một tài liệu và vị trí trong tài liệu. parentId: trả lời trong luồng
review_comments = Table(
    "review_comments", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    _fk("artifact_id", "artifactId", "artifacts.id", ondelete="CASCADE"),
    Column("anchor", JSONB),
    Column("parent_id", Text, key="parentId"),
    _fk("author_id", "authorId", "users.id", nullable=False, ondelete="CASCADE"),
    Column("body", Text, nullable=False),
    Column("round", Integer, nullable=False, server_default=text("1")),
    _ts("resolved_at", "resolvedAt", nullable=True, default=False),
    _fk("resolved_by", "resolvedBy", "users.id"),
    _ts("created_at", "createdAt"),
)

# Thông báo trong app; email gửi kèm do worker làm (emailStatus: none | queued | sent | skipped | failed)
notifications = Table(
    "notifications", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("user_id", "userId", "users.id", nullable=False, ondelete="CASCADE"),
    Column("kind", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("body", Text, nullable=False, server_default=text("''")),
    Column("link", Text, nullable=False, server_default=text("''")),
    _fk("kit_id", "kitId", "kits.id", ondelete="CASCADE"),
    _ts("read_at", "readAt", nullable=True, default=False),
    Column("email_status", Text, key="emailStatus", nullable=False, server_default=text("'none'")),
    Column("email_error", Text, key="emailError"),
    # số lần đã gộp vào dòng này (góp ý liên tiếp của cùng người trên cùng khóa khi chưa đọc)
    Column("grouped", Integer, nullable=False, server_default=text("1")),
    _ts("created_at", "createdAt"),
)

# Gửi gói sang LMS công ty qua API: ghi đúng phiên bản người soạn xác nhận, mã hoặc lỗi LMS trả về
lms_exports = Table(
    "lms_exports", meta, _id(),
    _fk("org_id", "orgId", "orgs.id", nullable=False),
    _fk("kit_id", "kitId", "kits.id", nullable=False, ondelete="CASCADE"),
    _fk("artifact_id", "artifactId", "artifacts.id", ondelete="SET NULL"),
    Column("kind", Text, nullable=False),
    Column("title", Text, nullable=False),
    Column("versions", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    # gói SCORM: cấu trúc khóa đã ghim lúc gửi (gửi lại dùng đúng cấu trúc này)
    Column("snapshot", JSONB),
    Column("status", Text, nullable=False, server_default=text("'queued'")),
    Column("remote_id", Text, key="remoteId"),
    Column("error", Text),
    Column("size", Integer),
    _fk("created_by", "createdBy", "users.id"),
    _ts("created_at", "createdAt"),
    _ts("updated_at", "updatedAt"),
    _ts("sent_at", "sentAt", nullable=True, default=False),
)

Index("lessons_kit", lessons.c.kitId, lessons.c.ord)
Index("artifacts_lesson", artifacts.c.lessonId, artifacts.c.ord)
Index("course_releases_kit", course_releases.c.kitId, course_releases.c.version, unique=True)
Index("notifications_user", notifications.c.userId, notifications.c.createdAt)
Index("lms_exports_kit", lms_exports.c.kitId, lms_exports.c.createdAt)


def func_now():  # noqa: ANN201 - giá trị now() của CSDL cho cột updated_at
    return text("now()")
