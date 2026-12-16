"""API của AI Slide Builder: bộ slide độc lập, Slide Workspace (chat), xuất PDF / PPTX, brand kit, theme, liên kết với Slide item."""
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Depends, Response
from pydantic import BaseModel, Field, StringConstraints

from app.modules.courses.ai_edit import ai_edit_block
from app.modules.courses.items import DECK
from app.modules.courses.service import gather, get_artifact, set_artifact
from app.modules.slides import ai, service, workspace
from app.modules.slides.pptx_export import deck_pptx, pptx_warnings
from app.modules.slides.render import deck_pdf
from app.modules.slides.service import get_presentation, presentation_dto, write
from app.modules.slides.themes import DEFAULT_THEME, resolve_theme
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.errors import bad_request
from app.shared.http import TxRouter
from app.shared.ids import uid
from app.shared.jobs import enqueue

router = TxRouter(dependencies=[Depends(require_editor)])
Editor = Annotated[AuthUser, Depends(require_editor)]
Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Hex = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
MAX_DECK_SLIDES = 100
MAX_SOURCES = 20


class NewPresentation(BaseModel):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""
    title: Line | None = None
    audience: Line | None = None
    slideCount: int = Field(ai.DEFAULT_SLIDES, ge=ai.MIN_SLIDES, le=ai.MAX_SLIDES)
    sourceIds: list[str] = Field(default_factory=list, max_length=MAX_SOURCES)
    themeId: str = DEFAULT_THEME
    brandKitId: str | None = None
    blank: bool = False  # bộ slide trống, tự soạn (không qua AI)


class OutlineSlide(BaseModel):
    title: Line
    points: list[Line] = Field(default_factory=list, max_length=ai.MAX_POINTS)


class OutlineBody(BaseModel):
    rev: int
    outline: list[OutlineSlide] = Field(min_length=1, max_length=ai.MAX_SLIDES)


class SavePresentation(BaseModel):
    rev: int
    title: Line | None = None
    slides: list[dict] | None = Field(None, max_length=MAX_DECK_SLIDES)
    themeId: str | None = None
    brandKitId: str | None = None
    clearBrandKit: bool = False


class Command(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]


class AiEdit(BaseModel):
    value: dict
    instruction: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=2000)]


class BrandKit(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    accent: Hex
    font: Literal["classic", "modern", "clean"] = "classic"
    logo: Annotated[str, StringConstraints(max_length=300)] | None = None
    footer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    isDefault: bool | None = None  # không gửi: giữ nguyên (bộ đầu tiên của công ty tự là mặc định)


class ThemeBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    accent: Hex
    font: Literal["classic", "modern", "clean"]
    bg: Hex = "#ffffff"


class LinkBody(BaseModel):
    presentationId: str


def _cover(title: str) -> dict:
    return {"id": uid("s"), "layout": "cover", "title": title, "notes": ""}


def _file(data: bytes, name: str, mime: str) -> Response:
    return Response(data, media_type=mime, headers={"content-disposition": f"attachment; filename=\"{quote(name)}\"; filename*=UTF-8''{quote(name)}"})


# ---------- bộ slide ----------
@router.get("/presentations")
def list_all(u: Editor) -> list[dict]:
    return service.list_presentations(u.org_id)


@router.post("/presentations")
def create(body: NewPresentation, u: Editor) -> dict:
    """Tạo bộ slide: trống (tự soạn) hoặc từ yêu cầu / tài liệu → AI lập dàn ý để người soạn duyệt trước khi soạn slide"""
    if not body.blank and len(body.prompt) < 5:
        raise bad_request("Mô tả bộ slide cần làm (ít nhất vài từ)")
    brand = body.brandKitId or service.default_brand_kit(u.org_id)
    service.check_look(u.org_id, body.themeId, brand)
    brief = {"prompt": body.prompt, "audience": body.audience, "slideCount": body.slideCount, "sourceIds": body.sourceIds}
    if body.blank:
        title = body.title or "Bộ slide mới"
        values = {"title": title, "status": "ready", "content": {"slides": [_cover(title)]}, "outline": []}
    else:
        hits = gather(u.org_id, body.sourceIds, ai.outline_queries(brief), 6, 12)
        o = ai.draft_outline(u.org_id, brief, hits)
        values = {"title": body.title or o["title"], "status": "outline", "outline": o["outline"]}
    p = service.one_insert(u, {**values, "themeId": body.themeId, "brandKitId": brand, "brief": brief})
    audit(u, "presentation.create", p["id"], {"blank": body.blank})
    return presentation_dto(p)


@router.get("/presentations/{pid}")
def read(pid: str, u: Editor) -> dict:
    return presentation_dto(get_presentation(u.org_id, pid))


@router.put("/presentations/{pid}")
def save(pid: str, body: SavePresentation, u: Editor) -> dict:
    """Lưu tự động: tên, slide, theme, brand kit. rev cũ hơn bản trên máy chủ thì 409"""
    p = get_presentation(u.org_id, pid)
    if p["status"] == "generating":
        raise bad_request("Bộ slide đang được AI soạn, chờ xong rồi sửa")
    service.check_look(u.org_id, body.themeId, body.brandKitId)
    values: dict = {}
    if body.title is not None:
        values["title"] = body.title
    if body.slides is not None:
        if not body.slides:
            raise bad_request("Bộ slide cần ít nhất một slide")
        values["content"] = {**p["content"], "slides": body.slides}
    if body.themeId is not None:
        values["themeId"] = body.themeId
    if body.brandKitId is not None or body.clearBrandKit:
        values["brandKitId"] = None if body.clearBrandKit else body.brandKitId
    return presentation_dto(write(p, body.rev, **values))


@router.put("/presentations/{pid}/outline")
def save_outline(pid: str, body: OutlineBody, u: Editor) -> dict:
    p = get_presentation(u.org_id, pid)
    if p["status"] not in ("outline", "failed"):
        raise bad_request("Bộ slide đã soạn, sửa trực tiếp trên slide")
    return presentation_dto(write(p, body.rev, outline=[s.model_dump() for s in body.outline]))


@router.post("/presentations/{pid}/generate")
def generate(pid: str, u: Editor) -> dict:
    """Duyệt dàn ý → AI soạn slide ở job nền"""
    p = get_presentation(u.org_id, pid)
    if p["status"] not in ("outline", "failed"):
        raise bad_request("Bộ slide đã soạn")
    if not p["outline"]:
        raise bad_request("Dàn ý trống")
    job = enqueue(u.org_id, "slides.generate", {"presentationId": p["id"]}, u.id)
    audit(u, "presentation.generate", p["id"])
    return presentation_dto(write(p, status="generating", jobId=job["id"]))


@router.delete("/presentations/{pid}")
def remove(pid: str, u: Editor) -> dict:
    p = get_presentation(u.org_id, pid)
    service.db_delete(p["id"])
    audit(u, "presentation.delete", p["id"], {"title": p["title"]})
    return {"ok": True}


# ---------- Slide Workspace ----------
@router.get("/presentations/{pid}/messages")
def messages(pid: str, u: Editor) -> list[dict]:
    return workspace.list_messages(u.org_id, pid)


@router.post("/presentations/{pid}/commands")
def command(pid: str, body: Command, u: Editor) -> list[dict]:
    return workspace.run_command(u, pid, body.text)


@router.post("/presentations/{pid}/messages/{mid}/{action}")
def decide(pid: str, mid: str, action: Literal["apply", "discard"], u: Editor) -> dict:
    r = workspace.decide(u, pid, mid, action == "apply")
    return presentation_dto(r) if action == "apply" else r


@router.post("/presentations/{pid}/ai-edit")
def ai_edit(pid: str, body: AiEdit, u: Editor) -> dict:
    """Sửa một slide bằng AI (nút AI trên canvas), tra đoạn nguồn của bộ slide"""
    p = get_presentation(u.org_id, pid)
    return ai_edit_block(u.org_id, (p["brief"] or {}).get("sourceIds") or [], "slide", body.value, body.instruction)


# ---------- xuất ----------
@router.get("/presentations/{pid}/export/check")
def export_check(pid: str, u: Editor) -> dict:
    p = get_presentation(u.org_id, pid)
    slides = p["content"]["slides"]
    return {"slides": len(slides), "pptx": pptx_warnings(slides, resolve_theme(u.org_id, p["themeId"], p["brandKitId"]))}


@router.get("/presentations/{pid}/export/{fmt}")
def export(pid: str, fmt: Literal["pdf", "pptx"], u: Editor) -> Response:
    p = get_presentation(u.org_id, pid)
    slides = p["content"]["slides"]
    if not slides:
        raise bad_request("Bộ slide chưa có slide")
    theme = resolve_theme(u.org_id, p["themeId"], p["brandKitId"])
    audit(u, f"presentation.export_{fmt}", p["id"])
    if fmt == "pdf":
        return _file(deck_pdf(u.org_id, slides, theme), f"{p['title']}.pdf", "application/pdf")
    return _file(deck_pptx(u.org_id, slides, theme), f"{p['title']}.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation")


# ---------- Slide item trong khóa tham chiếu một bộ slide ----------
def _link(a: dict, p: dict) -> dict:
    """Chép bản chụp slide của bộ slide vào item (item được version cùng khóa) và ghi bộ slide gốc + rev đã chép"""
    content = {**(a["content"] or {}), "slides": p["content"]["slides"], "presentation": {"id": p["id"], "title": p["title"], "rev": p["rev"]}}
    return set_artifact(a["id"], content=content)


def _deck_item(u: AuthUser, aid: str) -> dict:
    a = get_artifact(u.org_id, aid)
    if a["type"] != DECK:
        raise bad_request("Chỉ Slide item liên kết được bộ slide")
    if a["status"] == "generating":
        raise bad_request("Item đang được AI soạn")
    return a


@router.post("/artifacts/{aid}/presentation")
def link(aid: str, body: LinkBody, u: Editor) -> dict:
    """Dùng một bộ slide có sẵn cho Slide item: thay slide của item bằng bản chụp bộ slide"""
    a = _deck_item(u, aid)
    p = get_presentation(u.org_id, body.presentationId)
    if not p["content"]["slides"]:
        raise bad_request("Bộ slide chưa có slide")
    _link(a, p)
    audit(u, "presentation.link", a["id"], {"presentationId": p["id"]})
    return {"ok": True, "presentation": {"id": p["id"], "title": p["title"], "rev": p["rev"]}}


@router.post("/artifacts/{aid}/presentation/sync")
def sync(aid: str, u: Editor) -> dict:
    """Cập nhật item theo bản mới nhất của bộ slide gốc (ghi đè slide đã sửa trong item)"""
    a = _deck_item(u, aid)
    ref = (a["content"] or {}).get("presentation")
    if not ref:
        raise bad_request("Item chưa liên kết bộ slide")
    p = get_presentation(u.org_id, ref["id"])
    _link(a, p)
    return {"ok": True, "presentation": {"id": p["id"], "title": p["title"], "rev": p["rev"]}}


@router.delete("/artifacts/{aid}/presentation")
def unlink(aid: str, u: Editor) -> dict:
    a = _deck_item(u, aid)
    set_artifact(a["id"], content={k: v for k, v in (a["content"] or {}).items() if k != "presentation"})
    return {"ok": True}


@router.post("/artifacts/{aid}/presentation/extract")
def extract(aid: str, u: Editor) -> dict:
    """Tách slide của item thành bộ slide độc lập (dùng lại ngoài khóa) và liên kết item với bộ slide đó"""
    a = _deck_item(u, aid)
    slides = (a["content"] or {}).get("slides") or []
    if not slides:
        raise bad_request("Item chưa có slide")
    p = service.one_insert(u, {"title": a["title"], "status": "ready", "content": {"slides": slides}, "themeId": DEFAULT_THEME,
                               "brandKitId": service.default_brand_kit(u.org_id), "brief": {"prompt": a["summary"] or a["title"], "sourceIds": []}})
    _link(a, p)
    audit(u, "presentation.extract", p["id"], {"artifactId": a["id"]})
    return presentation_dto(p)


# ---------- brand kit, theme ----------
@router.get("/brand-kits")
def brand_kits(u: Editor) -> list[dict]:
    return service.list_brand_kits(u.org_id)


@router.post("/brand-kits")
def create_brand_kit(body: BrandKit, u: Editor) -> dict:
    return service.save_brand_kit(u.org_id, body.model_dump())


@router.put("/brand-kits/{bid}")
def update_brand_kit(bid: str, body: BrandKit, u: Editor) -> dict:
    return service.save_brand_kit(u.org_id, body.model_dump(), bid)


@router.delete("/brand-kits/{bid}")
def delete_brand_kit(bid: str, u: Editor) -> dict:
    service.delete_brand_kit(u.org_id, bid)
    return {"ok": True}


@router.get("/slide-themes")
def themes(u: Editor) -> list[dict]:
    return service.list_themes(u.org_id)


@router.post("/slide-themes")
def create_theme(body: ThemeBody, u: Editor) -> dict:
    return service.create_theme(u.org_id, body.name, {"accent": body.accent, "font": body.font, "bg": body.bg})


@router.delete("/slide-themes/{theme_id}")
def delete_theme(theme_id: str, u: Editor) -> dict:
    return {"ok": True, "moved": service.delete_theme(u.org_id, theme_id)}

