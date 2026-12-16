"""Dữ liệu mẫu: tổ chức "Công ty demo", 1 quản trị, 1 người soạn, 2 reviewer, 6 khóa học lấy từ prototype và vài lượt review.
Mỗi bài trong Tài liệu nhanh của prototype thành một Lesson có một Bài đọc (item "text" chứa blocks trực tiếp);
bài kiểm tra kèm theo thành item Quiz riêng (lesson_quiz) ở bài cuối; slide, video, tình huống, hướng dẫn vào bài "Thực hành và tổng kết";
đề kiểm tra chính thức vào bài Đánh giá cuối khóa (final_assessment).
Mật khẩu mẫu của mọi tài khoản: demo1234 (chỉ dùng cho môi trường phát triển). Chạy: python -m app.cli seed"""
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import select, text, update

from app.db.seed_exam import seed_exam
from app.modules.courses.items import QUIZ, TEXT, check_content, default_role
from app.modules.courses.service import set_artifact
from app.modules.identity.demo_accounts import ADMIN_EMAIL, AUTHOR_EMAIL, REVIEWER_EMAIL
from app.modules.sources.pipeline import process_text_now
from app.shared import tables as t
from app.shared.auth import hash_password
from app.shared.db import db, many, one

DEMO_PASSWORD = "demo1234"
P = json.loads((Path(__file__).parent / "seed-data" / "prototype.json").read_text(encoding="utf-8"))
META_KEYS = {"id", "kitId", "type", "title", "summary", "status", "updated", "img", "viewers", "sessions", "done", "link", "tutor"}
TABLES = ("orgs, users, sessions, skills, sources, doc_pages, doc_nodes, source_chunks, knowledge_units, knowledge_conflicts, kits, lessons, plan_messages, images, artifacts, questions, brand_kits, themes, presentations, presentation_messages, course_releases, artifact_versions, kit_reviews, review_comments, "
          "notifications, lms_exports, jobs, ai_usage, audit_logs")


def _content_of(a: dict) -> dict:
    return {k: v for k, v in a.items() if k not in META_KEYS}


def _vn_date(s: str) -> datetime:
    d, m, y = (int(x) for x in s.split("/"))
    return datetime(y, m, d, 10, tzinfo=UTC)


def _source_texts() -> dict[str, list[str]]:
    """Gom nội dung các khối trích cùng một tài liệu nguồn thành văn bản nguồn mẫu"""
    out: dict[str, list[str]] = {}
    for a in P["artifacts"].values():
        for lesson in a.get("lessons") or []:
            for b in lesson.get("blocks") or []:
                if not b.get("src"):
                    continue
                parts = str(b["src"]).split(" · ")
                file, sec = parts[0], parts[1] if len(parts) > 1 else None
                body = "\n".join(str(x) for x in [b.get("h"), b.get("p"), *(b.get("items") or []), *(b.get("steps") or []), b.get("code"),
                                                   *[" | ".join(r) for r in b.get("rows") or []]] if x)
                out.setdefault(file, []).append(f"## {sec or 'Nội dung'}\n{body}")
    return out


def reset_db() -> None:
    db().execute(text(f"truncate {TABLES} restart identity cascade"))


@dataclass
class SeedIds:
    orgId: str
    adminId: str
    authorId: str
    reviewerId: str
    reviewer2Id: str
    kits: dict[str, str] = field(default_factory=dict)


class _Linker:
    """Gắn trích nguồn của nội dung mẫu với đoạn nguồn thật (để phát hiện khi tài liệu nguồn đổi)"""

    def __init__(self) -> None:
        ch = t.source_chunks.c
        self.chunks = many(select(ch.id, ch.sourceId, ch.section, ch.version, t.sources.c.name).select_from(t.source_chunks.join(t.sources, t.sources.c.id == ch.sourceId)))

    def ref(self, src: str | None) -> dict | None:
        if not src:
            return None
        parts = src.split(" · ")
        sec = parts[1] if len(parts) > 1 else None
        c = next((x for x in self.chunks if x["name"] == parts[0] and x["section"] == sec), None)
        return {"sourceId": c["sourceId"], "chunkId": c["id"], "version": c["version"]} if c else None

    def _with_ref(self, x: dict) -> dict:
        r = self.ref(x.get("src"))
        return {**x, "srcRef": r} if r else x

    def link(self, c: dict) -> dict:
        out = dict(c)
        if c.get("blocks"):
            out["blocks"] = [self._with_ref(b) for b in c["blocks"]]
        if c.get("quiz"):
            out["quiz"] = {**c["quiz"], "questions": [self._with_ref(q) for q in c["quiz"]["questions"]]}
        return out


def _version(artifact_id: str, title: str, summary: str, content: dict, author_id: str, note: str) -> None:
    db().execute(t.artifact_versions.insert().values(artifactId=artifact_id, version=1, title=title, summary=summary, content=content, publishedBy=author_id, note=note))


PRACTICE_TITLE = "Thực hành và tổng kết"
PROTO_READING = "qr"  # loại "Tài liệu nhanh" trong prototype.json, chỉ đọc ở đây để chuyển sang item "text"


@dataclass
class _KitSeed:
    org_id: str
    author_id: str
    kit: dict
    linker: "_Linker"
    art_ids: dict[str, str]
    lessons: list[str] = field(default_factory=list)

    def lesson(self, title: str, kind: str = "lesson") -> str:
        row = one(t.lessons.insert().values(orgId=self.org_id, kitId=self.kit["id"], ord=len(self.lessons) + 1, kind=kind, title=title).returning(t.lessons.c.id))
        self.lessons.append(row["id"])
        return row["id"]

    def item(self, lesson_id: str, ord_: int, a: dict, title: str, content: dict, item_type: str | None = None, summary: str | None = None) -> str:
        kind = item_type or a["type"]
        summary = a["summary"] if summary is None else summary
        published = a["status"] == "published"
        linked = check_content(kind, self.linker.link(content))
        # bản xuất bản trùng hệt bản nháp, để "Phát hành khóa" không coi item mẫu là đã đổi
        content = {**linked, "plan": {"type": kind, "title": title, "summary": summary}}
        row = one(t.artifacts.insert().values(orgId=self.org_id, kitId=self.kit["id"], lessonId=lesson_id, ord=ord_, type=kind, title=title, summary=summary,
                                              role=default_role(kind, "lesson"), content=content,
                                              status="published" if published else "draft", publishedVersion=1 if published else None, img=a["img"],
                                              updatedAt=_vn_date(a["updated"].split(" ")[0])).returning(t.artifacts.c.id))
        if published:
            _version(row["id"], title, summary, content, self.author_id, "Bản đầu")
        return row["id"]


def _seed_kit(org_id: str, author_id: str, k: dict, src_ids: dict[str, str], linker: _Linker, art_ids: dict[str, str]) -> str:
    first = P["artifacts"].get(k["artifacts"][0]) if k["artifacts"] else None
    kit = one(t.kits.insert().values(
        orgId=org_id, title=k["title"], goal=k["desc"], skillId=k["skill"], level=k["level"], stage="ready", createdBy=author_id, img=(first or {}).get("img") or "server",
        details={"audience": k["audience"], "goals": k["goals"], "takeaways": k["takeaways"], "metrics": k["metrics"], "practice": k["practice"]},
        sourceIds=[src_ids[s["name"]] for s in k["sources"] if s["name"] in src_ids],
    ).returning(t.kits.c.id, t.kits.c.orgId))
    ks = _KitSeed(org_id, author_id, kit, linker, art_ids)
    arts = [(aid, P["artifacts"][aid]) for aid in k["artifacts"] if aid in P["artifacts"]]
    for aid, a in arts:
        if a["type"] != PROTO_READING:
            continue
        lessons = [x for x in a.get("lessons") or [] if x.get("kind") == "lesson"]
        for i, lesson in enumerate(lessons):
            lid = ks.lesson(lesson["title"])
            art_ids[f"{aid}#{i}"] = ks.item(lid, 1, a, lesson["title"], {"blocks": lesson.get("blocks") or []}, TEXT)
        quiz = a.get("quiz") or {}
        if lessons and quiz.get("questions"):  # bài kiểm tra của prototype thành Lesson Quiz riêng ở bài cuối
            art_ids[f"{aid}#quiz"] = ks.item(ks.lessons[-1], 2, a, f"Kiểm tra: {a['title']}", {"quiz": quiz}, QUIZ,
                                             f"Quiz · {len(quiz['questions'])} câu · đạt từ {quiz.get('passScore', 0)}%")
    others = [(aid, a) for aid, a in arts if a["type"] != PROTO_READING]
    if others:
        practice = ks.lesson(PRACTICE_TITLE)
        for n, (aid, a) in enumerate(others):
            art_ids[aid] = ks.item(practice, n + 1, a, a["title"], _content_of(a))
    return kit["id"]


def seed() -> SeedIds:
    reset_db()
    org_id = one(t.orgs.insert().values(name="Công ty demo").returning(t.orgs.c.id))["id"]
    pw = hash_password(DEMO_PASSWORD)
    db().execute(t.skills.insert(), [{"id": s["id"], "orgId": org_id, "name": s["name"], "group": s["comp"]} for s in P["skills"]])

    def person(email: str, name: str, role: str, title: str, color: str) -> str:
        return one(t.users.insert().values(orgId=org_id, email=email, name=name, passwordHash=pw, role=role, title=title, color=color).returning(t.users.c.id))["id"]

    admin = person(ADMIN_EMAIL, "Đỗ Minh Quân", "admin", "Quản trị hệ thống đào tạo", "#7a8b99")
    author = person(AUTHOR_EMAIL, "Nguyễn An", "author", "Chuyên viên thiết kế đào tạo", "#8b88c9")
    reviewer = person(REVIEWER_EMAIL, "Phạm Thu Hà", "reviewer", "Chuyên gia an toàn thông tin", "#4caf8e")
    reviewer2 = person("nam.lh@demo.local", "Lê Hoàng Nam", "reviewer", "Kỹ sư DevOps", "#5b9bd5")

    src_ids: dict[str, str] = {}
    for name, parts in _source_texts().items():
        s = one(t.sources.insert().values(orgId=org_id, name=name, mime="text/markdown", text="\n\n".join(parts), status="ready", uploadedBy=author).returning(t.sources.c.id))
        src_ids[name] = s["id"]
        process_text_now(s["id"])

    linker = _Linker()
    art_ids: dict[str, str] = {}
    kit_ids = {k["id"]: _seed_kit(org_id, author, k, src_ids, linker, art_ids) for k in P["kits"]}
    sec = one(select(t.kits.c.img).where(t.kits.c.id == kit_ids["k-sec"]))
    final = one(t.lessons.insert().values(orgId=org_id, kitId=kit_ids["k-sec"], ord=99, kind="assessment", title="Đánh giá cuối khóa").returning(t.lessons.c.id))
    seed_exam(org_id, kit_ids["k-sec"], sec["img"], author, final["id"])
    _seed_reviews(org_id, author, reviewer, reviewer2, kit_ids, art_ids)
    _seed_bank(org_id)
    return SeedIds(org_id, admin, author, reviewer, reviewer2, kit_ids)


def _seed_bank(org_id: str) -> None:
    """Đưa câu của các đề mẫu vào Question Bank (đề tạo qua API thì tự đồng bộ khi lưu)"""
    _v = t.artifact_versions.c
    for a in many(select(t.artifacts).where(t.artifacts.c.orgId == org_id, t.artifacts.c.type == "exam")):
        b = set_artifact(a["id"], content=a["content"])
        if a["publishedVersion"] and b["content"] != a["content"]:
            # bản đã xuất bản giống hệt bản nháp: gắn bankId cho cả hai để "chưa đổi" vẫn đúng
            v = one(select(t.artifact_versions).where(_v.artifactId == a["id"], _v.version == a["publishedVersion"]))
            if v and v["content"] == a["content"]:
                db().execute(update(t.artifact_versions).where(_v.artifactId == a["id"], _v.version == a["publishedVersion"]).values(content=b["content"]))


def _seed_reviews(org_id: str, author_id: str, ha_id: str, nam_id: str, kits: dict[str, str], arts: dict[str, str]) -> None:
    """Một khóa đang chờ review, một khóa cần sửa có góp ý, một khóa đã duyệt"""
    now = datetime.now(UTC)

    def day(n: int) -> datetime:
        return now + timedelta(days=n)

    def block_of(aid: str, i: int) -> dict | None:
        """Neo góp ý vào khối tiêu đề đầu tiên của Bài đọc"""
        lessons = [x for x in P["artifacts"].get(aid, {}).get("lessons") or [] if x.get("kind") == "lesson"]
        blocks = lessons[i].get("blocks") or [] if i < len(lessons) else []
        b = next((x for x in blocks if x.get("id") and x.get("h")), blocks[0] if blocks else None)
        return {"key": f"block:{b['id']}", "label": b.get("h") or lessons[i]["title"]} if b and b.get("id") else None

    base = {"orgId": org_id, "invitedBy": author_id, "message": "", "status": "pending", "decisionNote": "", "decidedAt": None, "due": None}
    db().execute(t.kit_reviews.insert(), [
        {**base, "kitId": kits["k-sec"], "reviewerId": ha_id, "message": "Chị xem giúp em phần nhận diện email lừa đảo và quy trình báo cáo đã đúng chính sách mới chưa ạ.", "due": day(3)},
        {**base, "kitId": kits["k-docker"], "reviewerId": nam_id, "message": "Anh rà giúp các lệnh sao lưu volume.", "status": "changes",
         "decisionNote": "Lệnh sao lưu cần dừng container trước, và thêm cảnh báo về quyền thư mục khi dùng bind mount.", "decidedAt": day(-1), "due": day(2)},
        {**base, "kitId": kits["k-leave"], "reviewerId": ha_id, "status": "approved", "decisionNote": "Nội dung đúng quy định nghỉ phép hiện hành.", "decidedAt": day(-3)},
    ])
    c1 = one(t.review_comments.insert().values(orgId=org_id, kitId=kits["k-docker"], artifactId=arts["a-qr#2"], anchor=block_of("a-qr", 2), authorId=nam_id,
                                               body="Ví dụ tar đang chạy khi container còn ghi dữ liệu: bản sao lưu có thể hỏng. Thêm bước docker stop trước khi sao lưu.").returning(t.review_comments.c.id))
    db().execute(t.review_comments.insert(), [
        {"orgId": org_id, "kitId": kits["k-docker"], "parentId": c1["id"], "artifactId": arts["a-qr#2"], "anchor": block_of("a-qr", 2), "authorId": author_id,
         "body": "Em đã thêm bước dừng container, anh xem lại giúp em."},
        {"orgId": org_id, "kitId": kits["k-docker"], "parentId": None, "artifactId": arts["a-qr#1"], "anchor": block_of("a-qr", 1), "authorId": nam_id,
         "body": "Nên nói rõ bind mount phụ thuộc quyền thư mục trên máy chủ (UID/GID)."},
    ])
