import hashlib
import re
from typing import Literal

from fastapi import Depends, File, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, select, update
from sqlalchemy.orm import aliased

from app.adapters.extract import kind_of
from app.config import settings
from app.modules.sources.pipeline import LABELS, STEPS, initial_pipeline, load_nodes, retry, start
from app.modules.sources.service import LIST_COLS, file_key, list_sources
from app.modules.sources.structure import outline_snapshot
from app.shared import tables as t
from app.shared.audit import audit
from app.shared.auth import AuthUser, require_editor
from app.shared.db import db, many, one
from app.shared.errors import AppError, bad_request, must
from app.shared.http import TxRouter
from app.shared.storage import put_file

router = TxRouter(dependencies=[Depends(require_editor)])
MB = 1024 * 1024
_s, _ch, _u, _c = t.sources.c, t.source_chunks.c, t.knowledge_units.c, t.knowledge_conflicts.c


def steps_of(s: dict) -> list[dict]:
    """Trạng thái từng bước để hiện trong Thư viện. Tài liệu tạo trước khi có pipeline: chỉ có các bước tới index."""
    pipe = s.get("pipeline") or {}
    legacy = not pipe and s.get("status") == "ready"
    out = []
    for st in STEPS:
        x = pipe.get(st) or {}
        status = x.get("status") or ("done" if legacy and STEPS.index(st) <= STEPS.index("index") else "pending")
        out.append({"key": st, "label": LABELS[st], **{k: v for k, v in x.items() if k not in ("needsOcr",)}, "status": status})
    return out


def _dto(s: dict) -> dict:
    return {**{k: v for k, v in s.items() if k != "pipeline"}, "steps": steps_of(s)}


def _owned(source_id: str, org_id: str) -> dict:
    return must(one(select(t.sources).where(_s.id == source_id, _s.orgId == org_id)), "Tài liệu")


@router.get("")
def sources(u: AuthUser = Depends(require_editor)) -> list[dict]:
    return [_dto(s) for s in list_sources(u.org_id)]


def _unit_cols() -> list:
    return [_u.id, _u.sourceId, _u.kind, _u.title, _u.body, _u.quote, _u.section, _u.pageStart, _u.pageEnd, _u.clusterId, _u.chunkId]


@router.get("/conflicts")
def conflicts(status: Literal["open", "resolved", "all"] = "open", u: AuthUser = Depends(require_editor)) -> list[dict]:
    """Mâu thuẫn giữa các tài liệu, kèm hai trích dẫn và tài liệu của từng bên"""
    ua, ub = aliased(t.knowledge_units), aliased(t.knowledge_units)
    q = (select(t.knowledge_conflicts, ua.c.sourceId.label("aSource"), ub.c.sourceId.label("bSource"))
         .join(ua, ua.c.id == _c.unitA).join(ub, ub.c.id == _c.unitB)
         .where(_c.orgId == u.org_id, ua.c.status != "archived", ub.c.status != "archived").order_by(_c.createdAt.desc()))
    if status != "all":
        q = q.where(_c.status == status)
    rows = many(q)
    ids = {x for r in rows for x in (r["unitA"], r["unitB"])}
    units = {x["id"]: x for x in many(select(*_unit_cols(), _s.name.label("sourceName")).join(t.sources, _s.id == _u.sourceId).where(_u.id.in_(ids)))} if ids else {}
    return [{"id": r["id"], "note": r["note"], "status": r["status"], "resolution": r["resolution"], "createdAt": r["createdAt"],
             "a": units.get(r["unitA"]), "b": units.get(r["unitB"])} for r in rows]


class Resolve(BaseModel):
    # a / b: nguồn đúng là bên đó, bên kia không dùng nữa; both: cả hai đúng (khác bối cảnh); dismiss: không phải mâu thuẫn
    choice: Literal["a", "b", "both", "dismiss"]
    note: str = Field("", max_length=500)


@router.post("/conflicts/{conflict_id}/resolve")
def resolve(conflict_id: str, body: Resolve, u: AuthUser = Depends(require_editor)) -> dict:
    c = must(one(select(t.knowledge_conflicts).where(_c.id == conflict_id, _c.orgId == u.org_id)), "Mâu thuẫn")
    loser = {"a": c["unitB"], "b": c["unitA"]}.get(body.choice)
    if loser:
        db().execute(update(t.knowledge_units).where(_u.id == loser).values(status="superseded"))
    res = f"{body.choice}: {body.note}".strip(": ")
    db().execute(update(t.knowledge_conflicts).where(_c.id == c["id"]).values(status="resolved", resolution=res, resolvedBy=u.id, resolvedAt=t.func_now()))
    audit(u, "source.conflict_resolve", c["id"], {"choice": body.choice})
    return {"ok": True}


@router.get("/{source_id}")
def source(source_id: str, u: AuthUser = Depends(require_editor)) -> dict:
    s = must(one(select(*LIST_COLS, _s.outline).where(_s.id == source_id, _s.orgId == u.org_id)), "Tài liệu")
    chunks = many(select(_ch.id, _ch.section, _ch.text, _ch.pageStart, _ch.pageEnd, _ch.tokens, _ch.hasTable)
                  .where(_ch.sourceId == s["id"], _ch.version == s["version"]).order_by(_ch.ord))
    return {**_dto(s), "chunks": chunks}


@router.get("/{source_id}/structure")
def structure(source_id: str, u: AuthUser = Depends(require_editor)) -> dict:
    s = _owned(source_id, u.org_id)
    nodes = load_nodes(s["id"], s["version"])
    return {"outline": outline_snapshot(nodes), "nodes": len(nodes)}


@router.get("/{source_id}/units")
def units(source_id: str, u: AuthUser = Depends(require_editor)) -> list[dict]:
    s = _owned(source_id, u.org_id)
    return many(select(*_unit_cols(), _u.status).where(and_(_u.sourceId == s["id"], _u.version == s["version"])).order_by(_u.createdAt, _u.id))


@router.post("/{source_id}/retry")
def retry_step(source_id: str, u: AuthUser = Depends(require_editor)) -> dict:
    job = retry(_owned(source_id, u.org_id), u.id)
    return {"jobId": job["id"]}


def _read(file: UploadFile | None) -> tuple[bytes, str, str]:
    if file is None:
        raise bad_request("Chưa chọn tệp")
    kind = kind_of(file.filename or "", file.content_type or "")
    limit = settings().SOURCE_MAX_MB * MB
    buf = file.file.read(limit + 1)
    if len(buf) > limit:
        raise bad_request(f"Tệp tối đa {settings().SOURCE_MAX_MB} MB")
    if not buf:
        raise bad_request("Tệp rỗng")
    return buf, kind, re.sub(r"[\\/]", "_", file.filename or "tai-lieu")[:160]


def _duplicate(org_id: str, digest: str) -> None:
    same = one(select(_s.id, _s.name).where(_s.orgId == org_id, _s.hash == digest))
    if same:
        raise AppError(409, "duplicate_source", f'Tệp này đã có trong thư viện: "{same["name"]}"')


@router.post("")
def upload(file: UploadFile | None = File(None), replace: str | None = None, u: AuthUser = Depends(require_editor)) -> dict:
    """Tải tài liệu mới, hoặc bản mới của tài liệu đã có (?replace=<id>). Tệp trùng nội dung với tệp đã có bị từ chối."""
    buf, kind, name = _read(file)
    digest = hashlib.sha256(buf).hexdigest()
    _duplicate(u.org_id, digest)
    values = {"name": name, "mime": f"application/{kind}", "status": "processing", "error": None, "hash": digest,
              "pipeline": initial_pipeline(), "pages": None, "summary": "", "keywords": [], "outline": []}
    if replace:
        old = _owned(replace, u.org_id)
        src = one(update(t.sources).where(_s.id == old["id"]).values(version=old["version"] + 1, updatedAt=t.func_now(), **values).returning(t.sources))
    else:
        src = one(t.sources.insert().values(orgId=u.org_id, uploadedBy=u.id, **values).returning(t.sources))
    put_file(file_key(src), buf)
    job = start(src, "ingest", u.id)
    audit(u, "source.new_version" if replace else "source.upload", src["id"], {"name": name, "version": src["version"]})
    return {"source": {k: src[k] for k in ("id", "name", "version", "status")}, "jobId": job["id"]}


@router.delete("/{source_id}")
def remove(source_id: str, u: AuthUser = Depends(require_editor)) -> dict:
    db().execute(delete(t.sources).where(_s.id == source_id, _s.orgId == u.org_id))
    return {"ok": True}

