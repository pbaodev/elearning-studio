"""Xuất bản cả khóa và tạo đề kiểm tra cuối khóa."""
from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel, Field

from app.modules.courses.lessons import assessment_lesson
from app.modules.courses.publish import has_unpublished_changes, publish_ready
from app.modules.courses.service import create_artifact, get_kit, is_bank, kit_artifacts
from app.modules.courses.validate import publish_issues
from app.modules.exams.spec import ExamSpec, exam_plan
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.http import TxRouter
from app.shared.jobs import enqueue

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


@router.post("/{kit_id}/exams")
def create_exam(kit_id: str, body: ExamSpec, u: Editor) -> dict:
    """Đề kiểm tra: AI soạn ngân hàng câu theo ma trận (chạy nền), từ Bài đọc của cả khóa. Đề của khóa nằm trong bài kiểm tra cuối khóa"""
    k = get_kit(u.org_id, kit_id)
    lesson = None if is_bank(k) else assessment_lesson(k)
    a = create_artifact(k, exam_plan(k, body), lesson_id=lesson["id"] if lesson else None)
    job = enqueue(u.org_id, "exam.generate", {"artifactId": a["id"]}, u.id)
    audit(u, "exam.create", a["id"], {"matrix": [c.model_dump() for c in body.matrix] if body.matrix else None, "levels": body.levels})
    return {"id": a["id"], "jobId": job["id"]}
