"""Bộ slide độc lập (không cần khóa), brand kit và theme của công ty."""
from sqlalchemy import select, update

from app.modules.slides.themes import BUILTIN_THEMES, DEFAULT_THEME, clean_tokens, resolve_theme, theme_row
from app.shared import tables as t
from app.shared.auth import AuthUser
from app.shared.db import many, one
from app.shared.errors import AppError, bad_request, must, not_found
from app.shared.http import js_time

_p, _b, _th = t.presentations.c, t.brand_kits.c, t.themes.c


def get_presentation(org_id: str, pid: str) -> dict:
    return must(one(select(t.presentations).where(_p.id == pid, _p.orgId == org_id)), "Bộ slide")


def one_insert(u: AuthUser, values: dict) -> dict:
    return one(t.presentations.insert().values(orgId=u.org_id, createdBy=u.id, **values).returning(t.presentations))


def db_delete(pid: str) -> None:
    one(t.presentations.delete().where(_p.id == pid).returning(_p.id))


def presentation_dto(p: dict) -> dict:
    slides = (p["content"] or {}).get("slides") or []
    return {"id": p["id"], "title": p["title"], "status": p["status"], "themeId": p["themeId"], "brandKitId": p["brandKitId"],
            "brief": p["brief"], "outline": p["outline"], "slides": slides, "rev": p["rev"], "jobId": p["jobId"],
            "theme": resolve_theme(p["orgId"], p["themeId"], p["brandKitId"]), "updatedAt": js_time(p["updatedAt"]), "createdAt": js_time(p["createdAt"])}


def list_presentations(org_id: str) -> list[dict]:
    rows = many(select(t.presentations).where(_p.orgId == org_id).order_by(_p.updatedAt.desc()))
    return [{"id": p["id"], "title": p["title"], "status": p["status"], "slideCount": len((p["content"] or {}).get("slides") or []),
             "cover": ((p["content"] or {}).get("slides") or [None])[0], "theme": resolve_theme(org_id, p["themeId"], p["brandKitId"]),
             "updatedAt": js_time(p["updatedAt"])} for p in rows]


def check_look(org_id: str, theme_id: str | None, brand_kit_id: str | None) -> None:
    if theme_id is not None and not theme_row(org_id, theme_id):
        raise bad_request("Không có theme này")
    if brand_kit_id and not one(select(_b.id).where(_b.id == brand_kit_id, _b.orgId == org_id)):
        raise bad_request("Không có brand kit này")


def default_brand_kit(org_id: str) -> str | None:
    r = one(select(_b.id).where(_b.orgId == org_id, _b.isDefault.is_(True)))
    return r["id"] if r else None


def write(p: dict, rev: int | None = None, **values: object) -> dict:
    """Ghi bộ slide, tăng rev. rev: bản client đang sửa; khác bản hiện tại thì báo 409 để không ghi chồng"""
    if rev is not None and rev != p["rev"]:
        raise AppError(409, "stale_presentation", "Bộ slide vừa được thay đổi ở nơi khác, đã tải lại bản mới nhất")
    return one(update(t.presentations).where(_p.id == p["id"]).values(**values, rev=_p.rev + 1, updatedAt=t.func_now()).returning(t.presentations))


# ---------- brand kit ----------
def brand_kit_dto(b: dict) -> dict:
    return {k: b[k] for k in ("id", "name", "accent", "font", "logo", "footer", "isDefault")} | {"updatedAt": js_time(b["updatedAt"])}


def list_brand_kits(org_id: str) -> list[dict]:
    return [brand_kit_dto(b) for b in many(select(t.brand_kits).where(_b.orgId == org_id).order_by(_b.isDefault.desc(), _b.createdAt))]


def save_brand_kit(org_id: str, values: dict, kit_id: str | None = None) -> dict:
    """Tạo / sửa brand kit; bộ đặt mặc định thì bỏ mặc định của các bộ khác. Bộ đầu tiên của công ty tự là mặc định"""
    current = one(select(_b.isDefault).where(_b.id == kit_id, _b.orgId == org_id)) if kit_id else None
    if kit_id and not current:
        raise not_found("Brand kit")
    first = not one(select(_b.id).where(_b.orgId == org_id))
    wanted = values.get("isDefault")
    is_default = first or (current["isDefault"] if wanted is None and current else bool(wanted))
    if is_default:
        one(update(t.brand_kits).where(_b.orgId == org_id, _b.isDefault.is_(True)).values(isDefault=False).returning(_b.id))
    vals = {**values, "isDefault": is_default, "accent": values["accent"].lower()}
    if kit_id:
        return brand_kit_dto(one(update(t.brand_kits).where(_b.id == kit_id).values(**vals, updatedAt=t.func_now()).returning(t.brand_kits)))
    return brand_kit_dto(one(t.brand_kits.insert().values(orgId=org_id, **vals).returning(t.brand_kits)))


def delete_brand_kit(org_id: str, kit_id: str) -> None:
    must(one(t.brand_kits.delete().where(_b.id == kit_id, _b.orgId == org_id).returning(_b.id)), "Brand kit")


# ---------- theme ----------
def list_themes(org_id: str) -> list[dict]:
    builtin = [{"id": k, "name": v["name"], "tokens": v["tokens"], "builtin": True} for k, v in BUILTIN_THEMES.items()]
    own = [{"id": r["id"], "name": r["name"], "tokens": clean_tokens(r["tokens"]), "builtin": False}
           for r in many(select(t.themes).where(_th.orgId == org_id).order_by(_th.createdAt))]
    return builtin + own


def create_theme(org_id: str, name: str, tokens: dict) -> dict:
    r = one(t.themes.insert().values(orgId=org_id, name=name, tokens=clean_tokens(tokens)).returning(t.themes))
    return {"id": r["id"], "name": r["name"], "tokens": r["tokens"], "builtin": False}


def delete_theme(org_id: str, theme_id: str) -> int:
    """Xóa theme công ty; bộ slide đang dùng theme này chuyển về theme mặc định. Trả về số bộ slide bị đổi"""
    if theme_id in BUILTIN_THEMES:
        raise bad_request("Theme dựng sẵn không xóa được")
    must(one(t.themes.delete().where(_th.id == theme_id, _th.orgId == org_id).returning(_th.id)), "Theme")
    moved = many(update(t.presentations).where(_p.orgId == org_id, _p.themeId == theme_id).values(themeId=DEFAULT_THEME, rev=_p.rev + 1).returning(_p.id))
    return len(moved)

