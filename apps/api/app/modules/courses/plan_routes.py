"""Plan workspace: kế hoạch khóa (canvas), câu hỏi lại (Clarify), lệnh chat → đề xuất thay đổi (diff) → áp dụng / bỏ; báo cáo QA."""
from typing import Annotated, Literal

from fastapi import Depends
from pydantic import BaseModel, Field, StringConstraints

from app.modules.courses import plan_service
from app.modules.courses.planning import MAX_LESSONS
from app.modules.courses.qa import qa_report
from app.modules.courses.service import get_kit
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.http import TxRouter

router = TxRouter(dependencies=[Depends(require_editor)])
Editor = Annotated[AuthUser, Depends(require_editor)]
Line = Annotated[str, StringConstraints(max_length=500)]
MIN_TARGET, MAX_TARGET = 5, 2400


class PlanObjective(BaseModel):
    id: str | None = Field(None, max_length=40)
    text: Line
    bloom: str | None = Field(None, max_length=20)
    unitIds: list[str] = Field(default_factory=list, max_length=50)


class PlanItem(BaseModel):
    id: str | None = Field(None, max_length=40)
    type: Literal["text", "deck", "video", "scenario", "exam"]
    title: str = Field(max_length=200)
    purpose: str = Field("", max_length=1000)
    minutes: int = Field(5, ge=1, le=240)
    objectiveIds: list[str] = Field(default_factory=list, max_length=10)


class PlanLesson(BaseModel):
    id: str | None = Field(None, max_length=40)
    t: str = Field(max_length=200)
    summary: str = Field("", max_length=1000)
    items: list[Line] = Field(default_factory=list, max_length=12)
    objectives: list[PlanObjective] = Field(default_factory=list, max_length=10)
    unitIds: list[str] = Field(default_factory=list, max_length=200)
    plan: list[PlanItem] = Field(default_factory=list, max_length=12)


class SavePlan(BaseModel):
    sections: list[PlanLesson] = Field(max_length=MAX_LESSONS)
    targetMinutes: int = Field(ge=MIN_TARGET, le=MAX_TARGET)


class Command(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=plan_service.MAX_COMMAND_CHARS)]


class Clarify(BaseModel):
    answers: dict[str, Annotated[str, StringConstraints(max_length=300)]] = Field(default_factory=dict)
    skip: bool = False


@router.get("/{kit_id}/plan")
def plan(kit_id: str, u: Editor) -> dict:
    return plan_service.plan_view(get_kit(u.org_id, kit_id))


@router.put("/{kit_id}/plan")
def save(kit_id: str, body: SavePlan, u: Editor) -> dict:
    """Sửa trực tiếp trên canvas; trả lại kế hoạch đã chuẩn hóa kèm cảnh báo độ phủ / thời lượng"""
    k = get_kit(u.org_id, kit_id)
    plan_service.save_plan(k, [s.model_dump() for s in body.sections], body.targetMinutes)
    return plan_service.plan_view(get_kit(u.org_id, kit_id))


@router.post("/{kit_id}/clarify")
def clarify(kit_id: str, body: Clarify, u: Editor) -> dict:
    plan_service.answer_clarify(get_kit(u.org_id, kit_id), body.answers, body.skip)
    return plan_service.plan_view(get_kit(u.org_id, kit_id))


@router.post("/{kit_id}/plan/commands")
def command(kit_id: str, body: Command, u: Editor) -> dict:
    """Lệnh chat ("thêm bài thực hành", "rút còn 45 phút") → đề xuất thay đổi, chưa ghi vào kế hoạch"""
    m = plan_service.command(get_kit(u.org_id, kit_id), body.text, u.id)
    return {"message": m, "messages": plan_service.messages(get_kit(u.org_id, kit_id))}


@router.post("/{kit_id}/plan/messages/{message_id}/apply")
def apply(kit_id: str, message_id: str, u: Editor) -> dict:
    k = get_kit(u.org_id, kit_id)
    plan_service.apply(k, message_id)
    audit(u, "kit.plan_apply", k["id"], {"message": message_id})
    return plan_service.plan_view(get_kit(u.org_id, kit_id))


@router.post("/{kit_id}/plan/messages/{message_id}/discard")
def discard(kit_id: str, message_id: str, u: Editor) -> dict:
    k = get_kit(u.org_id, kit_id)
    plan_service.discard(k, message_id)
    return plan_service.plan_view(k)


@router.get("/{kit_id}/qa")
def qa(kit_id: str, u: Editor) -> dict:
    return qa_report(get_kit(u.org_id, kit_id))
