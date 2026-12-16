"""API bài học: /api/kits/:id/lessons (tạo, sắp xếp), /api/kits/:id/releases (phiên bản cả khóa), /api/lessons/:id (sửa, xóa, item trong bài)."""
from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel, Field, StringConstraints

from app.modules.courses.lessons import (
    blank_content,
    create_lesson,
    create_release,
    delete_lesson,
    get_lesson,
    list_releases,
    patch_lesson,
    reorder_items,
    reorder_lessons,
)
from app.modules.courses.schemas import GenType
from app.modules.courses.service import create_artifact, get_kit
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.http import TxRouter
from app.shared.jobs import enqueue

kit_router = TxRouter(dependencies=[Depends(require_editor)])
router = TxRouter(dependencies=[Depends(require_editor)])
Editor = Annotated[AuthUser, Depends(require_editor)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
MAX_ORDER = 60


class NewLesson(BaseModel):
    title: Title
    summary: str = Field("", max_length=2000)
    objectives: list[Line] = Field(default_factory=list, max_length=10)


class PatchLesson(BaseModel):
    title: Title | None = None
    summary: str | None = Field(None, max_length=2000)
    objectives: list[Line] | None = Field(None, max_length=10)


class Order(BaseModel):
    ids: list[str] = Field(max_length=MAX_ORDER)


class NewItem(BaseModel):
    type: GenType
    title: Title
    summary: str = Field("", max_length=2000)
    # true: AI soạn từ Bài đọc của bài (chạy nền); false: item trống để tự soạn
    ai: bool = False


class Release(BaseModel):
    note: str = Field("", max_length=500)


@kit_router.post("/{kit_id}/lessons")
def add_lesson(kit_id: str, body: NewLesson, u: Editor) -> dict:
    lesson = create_lesson(get_kit(u.org_id, kit_id), body.title, body.summary, objectives=body.objectives)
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
    """Phát hành khóa: xuất bản các item sẵn sàng và ghim một bộ phiên bản cho cả khóa"""
    return create_release(u, get_kit(u.org_id, kit_id), body.note)


@router.patch("/{lesson_id}")
def edit_lesson(lesson_id: str, body: PatchLesson, u: Editor) -> dict:
    return patch_lesson(get_lesson(u.org_id, lesson_id), body.model_dump(exclude_none=True))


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
        a = create_artifact(k, plan, "draft", blank_content(body.type, body.title), lesson["id"])
        audit(u, "item.create", a["id"], {"ai": False})
        return {"id": a["id"]}
    a = create_artifact(k, plan, lesson_id=lesson["id"])
    job = enqueue(u.org_id, "artifact.generate", {"artifactId": a["id"]}, u.id)
    audit(u, "item.create", a["id"], {"ai": True})
    return {"id": a["id"], "jobId": job["id"]}


@router.post("/{lesson_id}/items/order")
def order_items(lesson_id: str, body: Order, u: Editor) -> dict:
    reorder_items(get_lesson(u.org_id, lesson_id), body.ids)
    return {"ok": True}

