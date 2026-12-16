"""API bài học: /api/kits/:id/lessons (tạo, sắp xếp), /api/kits/:id/releases (phát hành khóa), /api/lessons/:id (sửa, xóa, mục tiêu, item trong bài)."""
from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel, Field, StringConstraints

from app.modules.courses.items import QUIZ
from app.modules.courses.lessons import (
    blank_content,
    create_lesson,
    delete_lesson,
    get_lesson,
    patch_lesson,
    reorder_items,
    reorder_lessons,
)
from app.modules.courses.releases import create_release, list_releases
from app.modules.courses.schemas import GEN_TYPES, ItemRole, ItemType
from app.modules.courses.service import create_artifact, get_kit
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.errors import bad_request
from app.shared.http import TxRouter
from app.shared.jobs import enqueue

kit_router = TxRouter(dependencies=[Depends(require_editor)])
router = TxRouter(dependencies=[Depends(require_editor)])
Editor = Annotated[AuthUser, Depends(require_editor)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
MAX_ORDER = 60


class Objective(BaseModel):
    """Mục tiêu của bài; id trống là mục tiêu mới"""
    id: str | None = Field(None, max_length=40)
    text: Line
    bloom: str | None = Field(None, max_length=20)
    unitIds: list[str] = Field(default_factory=list, max_length=50)


class NewLesson(BaseModel):
    title: Title
    summary: str = Field("", max_length=2000)
    objectives: list[Objective] = Field(default_factory=list, max_length=10)


class PatchLesson(BaseModel):
    title: Title | None = None
    summary: str | None = Field(None, max_length=2000)
    objectives: list[Objective] | None = Field(None, max_length=10)


class Order(BaseModel):
    ids: list[str] = Field(max_length=MAX_ORDER)


class NewItem(BaseModel):
    type: ItemType
    title: Title
    # mục đích của item
    summary: str = Field("", max_length=2000)
    role: ItemRole | None = None
    required: bool = True
    # true: AI soạn từ tài liệu nguồn theo mục đích của item (chạy nền); false: item trống để tự soạn
    ai: bool = False


class Release(BaseModel):
    note: str = Field("", max_length=500)


@kit_router.post("/{kit_id}/lessons")
def add_lesson(kit_id: str, body: NewLesson, u: Editor) -> dict:
    lesson = create_lesson(get_kit(u.org_id, kit_id), body.title, body.summary, objectives=[o.model_dump() for o in body.objectives])
    audit(u, "lesson.create", lesson["id"])
    return lesson


@kit_router.post("/{kit_id}/lessons/order")
def order_lessons(kit_id: str, body: Order, u: Editor) -> dict:
    reorder_lessons(get_kit(u.org_id, kit_id), body.ids)
    return {"ok": True}


@kit_router.get("/{kit_id}/releases")
def releases(kit_id: str, u: Editor) -> list[dict]:
    return list_releases(get_kit(u.org_id, kit_id)["id"])


@kit_router.post("/{kit_id}/releases")
def release(kit_id: str, body: Release, u: Editor) -> dict:
    """Phát hành khóa: xuất bản các item sẵn sàng và chụp cấu trúc khóa (bài, thứ tự, item, phiên bản nội dung)"""
    return create_release(u, get_kit(u.org_id, kit_id), body.note)


@router.patch("/{lesson_id}")
def edit_lesson(lesson_id: str, body: PatchLesson, u: Editor) -> dict:
    return patch_lesson(get_lesson(u.org_id, lesson_id), body.model_dump(exclude_none=True, exclude={"objectives"}) | (
        {"objectives": [o.model_dump() for o in body.objectives]} if body.objectives is not None else {}))


@router.delete("/{lesson_id}")
def remove_lesson(lesson_id: str, u: Editor) -> dict:
    delete_lesson(u, get_lesson(u.org_id, lesson_id))
    return {"ok": True}


@router.post("/{lesson_id}/items")
def add_item(lesson_id: str, body: NewItem, u: Editor) -> dict:
    lesson = get_lesson(u.org_id, lesson_id)
    k = get_kit(u.org_id, lesson["kitId"])
    plan = {"type": body.type, "title": body.title, "summary": body.summary}
    if not body.ai:
        a = create_artifact(k, plan, "draft", blank_content(body.type, body.title, k), lesson["id"], body.role, body.required)
        audit(u, "item.create", a["id"], {"ai": False})
        return {"id": a["id"]}
    if body.type not in GEN_TYPES:
        raise bad_request("Quiz soạn theo ma trận đề: dùng Tạo Quiz" if body.type == QUIZ else "AI chưa soạn được loại item này, tạo item trống để tự soạn")
    a = create_artifact(k, plan, lesson_id=lesson["id"], role=body.role, required=body.required)
    job = enqueue(u.org_id, "artifact.generate", {"artifactId": a["id"]}, u.id)
    audit(u, "item.create", a["id"], {"ai": True})
    return {"id": a["id"], "jobId": job["id"]}


@router.post("/{lesson_id}/items/order")
def order_items(lesson_id: str, body: Order, u: Editor) -> dict:
    reorder_items(get_lesson(u.org_id, lesson_id), body.ids)
    return {"ok": True}

