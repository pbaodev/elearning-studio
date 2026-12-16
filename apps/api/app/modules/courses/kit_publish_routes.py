"""Xuất bản cả khóa và tạo Quiz cho một bài hoặc bài Đánh giá cuối khóa."""
from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel, Field

from app.modules.courses.lessons import exam_placement
from app.modules.courses.publish import has_unpublished_changes, publish_ready
from app.modules.courses.schemas import ItemRole
from app.modules.courses.service import create_artifact, get_kit, is_bank, kit_artifacts
from app.modules.courses.validate import publish_issues
from app.modules.exams.spec import ExamSpec, exam_plan
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.http import TxRouter
from app.shared.jobs import enqueue
from app.shared.validation import Id

router = TxRouter(dependencies=[Depends(require_editor)])
Editor = Annotated[AuthUser, Depends(require_editor)]


class PublishAll(BaseModel):
    note: str = Field("", max_length=500)
    ids: list[str] | None = Field(None, max_length=100)


@router.get("/{kit_id}/publish-status")
def publish_status(kit_id: str, u: Editor) -> dict:
    """Từng item xuất bản chưa, có thay đổi chưa xuất bản, có gì chặn"""
    k = get_kit(u.org_id, kit_id)
    return {"items": [{
        "id": a["id"], "type": a["type"], "title": a["title"], "status": a["status"], "publishedVersion": a["publishedVersion"],
        "changed": a["status"] != "generating" and has_unpublished_changes(a), "issues": publish_issues(a),
    } for a in kit_artifacts(k["id"])]}


@router.post("/{kit_id}/publish-all")
def publish_all(kit_id: str, body: PublishAll, u: Editor) -> dict:
    return publish_ready(u, get_kit(u.org_id, kit_id), body.note or "Xuất bản cả khóa", body.ids)


class KitExam(ExamSpec):
    lessonId: Id | None = None
    role: ItemRole | None = None


@router.post("/{kit_id}/exams")
def create_exam(kit_id: str, body: KitExam, u: Editor) -> dict:
    """Quiz: AI soạn ngân hàng câu theo ma trận (chạy nền). Đặt vào bài cho trước (Knowledge Check / Lesson Quiz)
    hoặc bài Đánh giá cuối khóa (Final Assessment); đề của Kho đề không thuộc bài nào"""
    k = get_kit(u.org_id, kit_id)
    lesson, role = (None, None) if is_bank(k) else exam_placement(u.org_id, k, body.lessonId, body.role)
    spec = ExamSpec.model_validate(body.model_dump(include=set(ExamSpec.model_fields)))
    a = create_artifact(k, exam_plan(k, spec), lesson_id=lesson["id"] if lesson else None, role=role)
    job = enqueue(u.org_id, "exam.generate", {"artifactId": a["id"]}, u.id)
    audit(u, "exam.create", a["id"], {"matrix": [c.model_dump() for c in body.matrix] if body.matrix else None, "levels": body.levels})
    return {"id": a["id"], "jobId": job["id"]}
