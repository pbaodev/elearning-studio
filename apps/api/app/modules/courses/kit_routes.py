"""Khóa học: tạo từ mục tiêu, chi tiết, dàn ý (các bài học), tạo bài và Learning Item của từng bài."""
from typing import Annotated, Literal

from fastapi import Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import delete, select, update

from app.modules.courses.drafts import suggest_plan_item
from app.modules.courses.items import LESSON_QUIZ, TYPE_NAMES
from app.modules.courses.lessons import create_lesson
from app.modules.courses.plan_routes import MAX_TARGET, MIN_TARGET, PlanItem, PlanObjective
from app.modules.courses.planning import QUIZ
from app.modules.courses.schemas import GenType
from app.modules.courses.service import brief_of, create_artifact, get_kit, kit_dto, list_kits, patch_kit, set_artifact
from app.modules.courses.source_changes import source_changes
from app.modules.exams.spec import ExamSpec, MatrixCell, exam_plan
from app.shared import tables as t
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.db import db, many, one
from app.shared.errors import bad_request, conflict
from app.shared.http import TxRouter
from app.shared.jobs import enqueue

router = TxRouter(dependencies=[Depends(require_editor)])
Editor = Annotated[AuthUser, Depends(require_editor)]
_k = t.kits.c
Line = Annotated[str, StringConstraints(max_length=500)]
GOAL_PREVIEW = 60


MAX_LESSONS = 12
MIN_QUIZ_QUESTIONS, MAX_QUIZ_QUESTIONS = 3, 10  # Quiz cuối bài: số câu theo thời lượng dự kiến (1 phút / câu)


class OutlineSection(BaseModel):
    """Một bài trong dàn ý: tên bài, các ý chính, mục tiêu, đơn vị kiến thức và kế hoạch Learning Item (plan); formats là bản cũ"""
    id: str | None = Field(None, max_length=40)
    t: str = Field(max_length=200)
    summary: str = Field("", max_length=1000)
    items: list[Line] = Field(default_factory=list, max_length=12)
    formats: list[GenType] = Field(default_factory=lambda: ["text"], min_length=1, max_length=4)
    objectives: list[PlanObjective] = Field(default_factory=list, max_length=10)
    unitIds: list[str] = Field(default_factory=list, max_length=200)
    plan: list[PlanItem] = Field(default_factory=list, max_length=12)


class Outline(BaseModel):
    sections: list[OutlineSection] = Field(max_length=MAX_LESSONS)
    unassigned: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    totalMinutes: int | None = None


class Theme(BaseModel):
    """giao diện khóa: màu nhấn và bộ font"""
    accent: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    font: Literal["classic", "modern", "clean"]


class NewKit(BaseModel):
    goal: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=5000)]
    sourceIds: list[str] = Field(default_factory=list, max_length=20)
    skillId: str | None = None
    level: int | None = Field(None, ge=1, le=3)
    targetMinutes: int | None = Field(None, ge=MIN_TARGET, le=MAX_TARGET)
    audience: str | None = Field(None, max_length=3000)


class PatchKit(BaseModel):
    title: str | None = Field(None, max_length=200)
    desc: str | None = Field(None, max_length=3000)
    audience: str | None = Field(None, max_length=3000)
    goals: list[Line] | None = Field(None, max_length=20)
    takeaways: list[Line] | None = Field(None, max_length=20)
    metrics: list[Line] | None = Field(None, max_length=20)
    practice: Literal["less", "balanced", "more"] | None = None
    skill: str | None = None
    level: int | None = Field(None, ge=1, le=3)
    outline: Outline | None = None
    targetMinutes: int | None = Field(None, ge=MIN_TARGET, le=MAX_TARGET)
    sourceIds: list[str] | None = Field(None, max_length=20)
    warnings: list[str] | None = None
    theme: Theme | None = None
    img: str | None = Field(None, max_length=300)


class PlanItemRequest(BaseModel):
    type: GenType
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=5000)]


def _assert_skill(org_id: str, skill_id: str) -> None:
    if not one(select(t.skills.c.id).where(t.skills.c.id == skill_id, t.skills.c.orgId == org_id)):
        raise bad_request("Kỹ năng không tồn tại")


def _own_sources(org_id: str, ids: list[str]) -> list[str]:
    if not ids:
        return []
    return [r["id"] for r in many(select(t.sources.c.id).where(t.sources.c.orgId == org_id, t.sources.c.id.in_(ids)))]


@router.get("")
def kits(u: Editor) -> list[dict]:
    return list_kits(u.org_id)


@router.get("/{kit_id}")
def kit(kit_id: str, u: Editor) -> dict:
    return kit_dto(get_kit(u.org_id, kit_id))


def _initial_details(body: NewKit) -> dict:
    extra = {"targetMinutes": body.targetMinutes, "audienceHint": body.audience}
    return {"goalText": body.goal, **{key: v for key, v in extra.items() if v}}


@router.post("")
def create(body: NewKit, u: Editor) -> dict:
    """Tạo khóa từ mô tả mục tiêu + tài liệu nguồn: AI soạn chi tiết ở job nền"""
    if body.skillId:
        _assert_skill(u.org_id, body.skillId)
    k = one(t.kits.insert().values(orgId=u.org_id, title=body.goal[:GOAL_PREVIEW], goal=body.goal, sourceIds=_own_sources(u.org_id, body.sourceIds), createdBy=u.id,
                                   skillId=body.skillId, level=body.level, details=_initial_details(body)).returning(t.kits))
    job = enqueue(u.org_id, "kit.draft", {"kitId": k["id"]}, u.id)
    patch_kit(k["id"], details={"job": job["id"]})
    audit(u, "kit.create", k["id"])
    return {"id": k["id"], "jobId": job["id"]}


@router.patch("/{kit_id}")
def patch(kit_id: str, body: PatchKit, u: Editor) -> dict:
    k = get_kit(u.org_id, kit_id)
    b = body.model_dump(exclude_unset=True)
    if b.get("skill") == "":
        b["skill"] = None
    if b.get("skill"):
        _assert_skill(u.org_id, b["skill"])
    values: dict = {"sourceIds": _own_sources(u.org_id, b["sourceIds"]) if b.get("sourceIds") is not None else k["sourceIds"]}
    for key, col in (("title", "title"), ("desc", "goal"), ("skill", "skillId"), ("img", "img"), ("level", "level")):
        if key in b and (b[key] is not None or key == "skill"):
            values[col] = b[key]
    details = {key: b[key] for key in ("theme", "audience", "goals", "takeaways", "metrics", "practice", "outline", "warnings", "targetMinutes") if b.get(key) is not None}
    patch_kit(k["id"], values, details)
    return kit_dto(get_kit(u.org_id, k["id"]))


@router.get("/{kit_id}/source-changes")
def changes(kit_id: str, u: Editor) -> list[dict]:
    return source_changes(get_kit(u.org_id, kit_id)["id"])


@router.delete("/{kit_id}")
def remove(kit_id: str, u: Editor) -> dict:
    k = get_kit(u.org_id, kit_id)
    db().execute(delete(t.kits).where(_k.id == k["id"]))
    audit(u, "kit.delete", k["id"], {"title": k["title"]})
    return {"ok": True}


@router.post("/{kit_id}/outline")
def outline(kit_id: str, u: Editor) -> dict:
    k = get_kit(u.org_id, kit_id)
    job = enqueue(u.org_id, "kit.outline", {"kitId": k["id"]}, u.id)
    patch_kit(k["id"], details={"job": job["id"]})
    return {"jobId": job["id"]}


@router.post("/{kit_id}/plan-item")
def plan_item(kit_id: str, body: PlanItemRequest, u: Editor) -> dict:
    """AI đặt tên và mục đích cho tài liệu người soạn muốn thêm"""
    k = get_kit(u.org_id, kit_id)
    return {"type": body.type, **suggest_plan_item(u.org_id, brief_of(k), body.type, body.instruction)}


def _plan_items(sec: dict) -> list[dict]:
    """Item của bài theo kế hoạch; dàn ý cũ (chỉ có formats) thì mỗi dạng một item"""
    if sec.get("plan"):
        return sec["plan"]
    title = sec["t"].strip() or "Bài học"
    return [{"type": f, "title": title if i == 0 else f"{TYPE_NAMES[f]}: {title}", "purpose": "", "objectiveIds": []}
            for i, f in enumerate(dict.fromkeys(sec.get("formats") or ["text"]))]


def _generate_lesson(k: dict, sec: dict, u: AuthUser) -> list[str]:
    """Một bài của kế hoạch: bài học (mục tiêu, unit căn cứ) và các item; Quiz cuối bài soạn theo ma trận sau các item khác"""
    title = sec["t"].strip() or "Bài học"
    points = [x for x in sec.get("items") or [] if x]
    lesson = create_lesson(k, title, sec.get("summary") or "; ".join(points), objectives=sec.get("objectives") or [], unit_ids=sec.get("unitIds") or [])
    oids = {o["id"] for o in lesson["objectives"]}
    ids = []
    for it in _plan_items(sec):
        objectives = [o for o in it.get("objectiveIds") or [] if o in oids]
        if it["type"] == QUIZ:
            questions = max(MIN_QUIZ_QUESTIONS, min(MAX_QUIZ_QUESTIONS, int(it.get("minutes") or MIN_QUIZ_QUESTIONS)))
            spec = ExamSpec(title=it["title"], focus=title, matrix=[MatrixCell(type="mc", level=1, count=questions)], reserve=1, mode="practice",
                            minutes=max(5, questions))
            a = create_artifact(k, {**exam_plan(k, spec), "minutes": it.get("minutes"), "unitIds": sec.get("unitIds") or []}, lesson_id=lesson["id"],
                                role=LESSON_QUIZ)
            kind = "exam.generate"
        else:
            plan = {"type": it["type"], "title": it["title"], "summary": it.get("purpose") or lesson["summary"], "points": points,
                    "minutes": it.get("minutes"), "unitIds": sec.get("unitIds") or [], "objectiveIds": objectives}
            a = create_artifact(k, plan, lesson_id=lesson["id"])
            kind = "artifact.generate"
        if objectives:
            set_artifact(a["id"], objectiveIds=objectives)
        enqueue(u.org_id, kind, {"artifactId": a["id"]}, u.id)
        ids.append(a["id"])
    return ids


@router.post("/{kit_id}/generate")
def generate(kit_id: str, u: Editor) -> dict:
    """Mỗi mục dàn ý thành một bài học với các Learning Item đã chọn; AI soạn từng item (mỗi item một job)"""
    k = get_kit(u.org_id, kit_id)
    sections = ((k["details"] or {}).get("outline") or {}).get("sections") or []
    if not sections:
        raise bad_request("Dàn ý chưa có bài nào")
    # khóa nguyên tử: hai lần bấm cùng lúc chỉ một lần được tạo
    locked = one(update(t.kits).where(_k.id == k["id"], _k.stage.in_(["details", "outline"])).values(stage="generating", updatedAt=t.func_now()).returning(_k.id))
    if not locked:
        raise conflict("Khóa này đã được tạo nội dung")
    ids = [x for sec in sections for x in _generate_lesson(k, sec, u)]
    patch_kit(k["id"], {"stage": "ready"})
    audit(u, "kit.generate", k["id"], {"lessons": len(sections), "items": len(ids)})
    return {"artifactIds": ids}
