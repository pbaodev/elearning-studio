"""Trạng thái từng bước pipeline trong sources.pipeline: {bước: {status, progress, error, ...điểm khôi phục}}"""
from sqlalchemy import update

from app.shared import tables as t
from app.shared.db import db


def set_step(s: dict, step: str, **values: object) -> dict:
    pipe = dict(s["pipeline"] or {})
    pipe[step] = {**(pipe.get(step) or {}), **values}
    db().execute(update(t.sources).where(t.sources.c.id == s["id"]).values(pipeline=pipe, updatedAt=t.func_now()))
    return {**s, "pipeline": pipe}


def step_state(s: dict, step: str) -> dict:
    return (s["pipeline"] or {}).get(step) or {}
