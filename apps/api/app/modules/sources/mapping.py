"""Bước Map: đối chiếu đơn vị kiến thức trong cả tổ chức.

- Trùng: hai đơn vị rất gần nghĩa và cùng các con số → cùng cluster_id (một ý, nhiều nguồn).
- Mâu thuẫn: hai đơn vị gần nghĩa từ hai tài liệu khác nhau nhưng nói khác nhau (vd 60 ngày / 30 ngày) → ghi vào
  knowledge_conflicts để người soạn chọn nguồn đúng. AI xét từng cặp; AI giả lập so các con số.
"""
import re

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.adapters.ai import ai_json
from app.modules.sources.state import set_step, step_state
from app.shared import tables as t
from app.shared.db import db, many

DUP_SIM = 0.95
RELATED_SIM = 0.80
NEIGHBORS = 5
UNITS_PER_JOB = 150
_u = t.knowledge_units.c


class Verdict(BaseModel):
    pair: int
    conflict: bool
    note: str


class Verdicts(BaseModel):
    verdicts: list[Verdict]


def numbers(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", s))


def _neighbors(u: dict) -> list[dict]:
    dist = _u.embedding.cosine_distance(u["embedding"])
    return many(select(_u.id, _u.sourceId, _u.title, _u.body, _u.quote, _u.clusterId, (1 - dist).label("sim"))
                .where(_u.orgId == u["orgId"], _u.status == "active", _u.id != u["id"], _u.embedding.is_not(None))
                .order_by(dist).limit(NEIGHBORS))


def _mock_verdicts(pairs: list[tuple[dict, dict]]) -> dict:
    out = []
    for i, (a, b) in enumerate(pairs):
        na, nb = numbers(a["quote"]), numbers(b["quote"])
        clash = bool(na and nb and na != nb)
        out.append({"pair": i, "conflict": clash, "note": f"Một nguồn ghi {', '.join(sorted(na))}, nguồn kia ghi {', '.join(sorted(nb))}" if clash else ""})
    return {"verdicts": out}


def _judge(org_id: str, pairs: list[tuple[dict, dict]]) -> list[dict]:
    if not pairs:
        return []
    r = ai_json(org_id=org_id, feature="source.conflicts", schema=Verdicts,
                system="Mỗi cặp là hai trích dẫn từ hai tài liệu nội bộ về cùng một chủ đề. conflict = true khi hai trích dẫn mâu thuẫn "
                       "(con số, điều kiện, quy định khác nhau). note: một câu tiếng Việt nói rõ khác ở đâu.",
                input="\n\n".join(f"[P{i}]\nA: {a['quote']}\nB: {b['quote']}" for i, (a, b) in enumerate(pairs)),
                mock=lambda: _mock_verdicts(pairs))
    return [{**v, "a": pairs[v["pair"]][0], "b": pairs[v["pair"]][1]} for v in r["verdicts"] if 0 <= v["pair"] < len(pairs) and v["conflict"]]


def run(s: dict) -> bool:
    state = step_state(s, "map")
    done = int(state.get("done", 0))
    units = many(select(t.knowledge_units).where(_u.sourceId == s["id"], _u.version == s["version"], _u.status == "active")
                 .order_by(_u.createdAt, _u.id).offset(done).limit(UNITS_PER_JOB + 1))
    work, more = units[:UNITS_PER_JOB], len(units) > UNITS_PER_JOB
    pairs: list[tuple[dict, dict]] = []
    dups = int(state.get("duplicates", 0))
    for u in work:
        cluster = u["clusterId"]
        for n in _neighbors(u):
            sim = float(n["sim"] or 0)
            same_numbers = numbers(n["quote"]) == numbers(u["quote"])
            if sim >= DUP_SIM and same_numbers and not cluster:
                cluster = n["clusterId"] or n["id"]
                if not n["clusterId"]:
                    db().execute(update(t.knowledge_units).where(_u.id == n["id"]).values(clusterId=cluster))
                dups += 1
            elif sim >= RELATED_SIM and n["sourceId"] != u["sourceId"] and not same_numbers:
                pairs.append((n, u))
        db().execute(update(t.knowledge_units).where(_u.id == u["id"]).values(clusterId=cluster or u["id"]))
    found = _judge(s["orgId"], pairs)
    for c in found:
        a, b = sorted([c["a"]["id"], c["b"]["id"]])
        db().execute(pg_insert(t.knowledge_conflicts).values(orgId=s["orgId"], unitA=a, unitB=b, note=c["note"]).on_conflict_do_nothing())
    set_step(s, "map", done=done + len(work), duplicates=dups, conflicts=int(state.get("conflicts", 0)) + len(found))
    return more
