"""AI Gateway: một chỗ gọi AI cho cả API và Worker, áp chung hạn mức tháng và ghi lượng token.
Gọi máy chủ AI nào là việc của adapters/ai_provider.py (theo AI_PROVIDER). AI_PROVIDER=mock trả kết quả giả lập (test, chạy không có key)."""
import base64
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from functools import lru_cache

from pydantic import BaseModel
from sqlalchemy import func, select

from app.adapters.ai_provider import OpenAIProvider, build_client, config_from
from app.adapters.mock_embed import mock_embed
from app.config import settings
from app.shared import tables as t
from app.shared.db import db, independent, scalar
from app.shared.errors import AppError

EMBED_BATCH = 96
IMAGE_TOKEN_EQUIV = 4000  # giá ảnh tính theo ảnh; quy đổi tương đương token để vào chung hạn mức
IMAGE_PROMPT = ("Ảnh minh họa cho tài liệu đào tạo nội bộ doanh nghiệp. Phong cách ảnh chụp chân thực, ánh sáng tự nhiên, bố cục gọn. "
                "Không có chữ, không logo, không thương hiệu thật, không người nổi tiếng. Nội dung: {prompt}")


def is_mock() -> bool:
    return settings().AI_PROVIDER == "mock"


@lru_cache
def _provider() -> OpenAIProvider:
    cfg = config_from(settings())
    return OpenAIProvider(cfg, build_client(cfg))


_usage_inline: ContextVar[bool] = ContextVar("ai_usage_inline", default=False)


@contextmanager
def usage_in_transaction() -> Iterator[None]:
    """Ghi ai_usage trong giao dịch đang mở. Dùng cho seed: giao dịch riêng sẽ chờ khóa TRUNCATE và org chưa commit"""
    token = _usage_inline.set(True)
    try:
        yield
    finally:
        _usage_inline.reset(token)


def _track(org_id: str, feature: str, model: str, inp: int = 0, out: int = 0) -> None:
    row = t.ai_usage.insert().values(orgId=org_id, feature=feature, model=model, inputTokens=inp or 0, outputTokens=out or 0)
    if _usage_inline.get():
        db().execute(row)
        return
    # giao dịch riêng: lượng token đã dùng vẫn được ghi khi thao tác chính lỗi
    with independent() as c:
        c.execute(row)


def month_start() -> datetime:
    return datetime.now(UTC).astimezone().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def month_usage(org_id: str) -> int:
    u = t.ai_usage.c
    return int(scalar(select(func.coalesce(func.sum(u.inputTokens + u.outputTokens), 0)).where(u.orgId == org_id, u.createdAt >= month_start())) or 0)


def _check_quota(org_id: str) -> None:
    quota = scalar(select(t.orgs.c.aiMonthlyTokens).where(t.orgs.c.id == org_id))
    if quota is not None and month_usage(org_id) >= quota:
        raise AppError(429, "ai_quota", "Tổ chức đã dùng hết hạn mức AI tháng này")


def ai_json(*, org_id: str, feature: str, system: str, input: str, schema: type[BaseModel], mock: Callable[[], dict], strong: bool = False) -> dict:
    """Gọi AI trả JSON đúng schema (structured output). Trả dict đã kiểm tra theo schema."""
    if is_mock():
        _track(org_id, feature, "mock")
        return schema.model_validate(mock()).model_dump()
    _check_quota(org_id)
    model = settings().AI_MODEL_STRONG if strong else settings().AI_MODEL
    out, usage = _provider().complete_json(model=model, system=system, input=input, schema=schema)
    _track(org_id, feature, model, usage.input, usage.output)
    if out is None:
        raise AppError(502, "ai_failed", "AI không trả về kết quả hợp lệ, vui lòng thử lại")
    return out


def embed(org_id: str, texts: list[str]) -> list[list[float]]:
    """Vector cho tìm kiếm theo nghĩa. Không cấu hình AI_EMBED_MODEL thì dùng vector băm tại chỗ (tìm theo từ chung)"""
    if not texts:
        return []
    model = settings().AI_EMBED_MODEL
    if is_mock() or not model:
        return [mock_embed(x) for x in texts]
    _check_quota(org_id)
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        vecs, tokens = _provider().embed(model=model, texts=texts[i:i + EMBED_BATCH])
        out.extend(vecs)
        _track(org_id, "embed", model, tokens, 0)
    return out


def image_gen(org_id: str, prompt: str) -> bytes | None:
    """Ảnh minh họa cho tài liệu đào tạo (PNG ngang 3:2). None (mock hoặc chưa cấu hình AI_IMAGE_MODEL): bên gọi tự vẽ ảnh thay thế"""
    model = settings().AI_IMAGE_MODEL
    if is_mock() or not model:
        return None
    _check_quota(org_id)
    b64, usage = _provider().image(model=model, prompt=IMAGE_PROMPT.format(prompt=prompt))
    if not b64:
        raise RuntimeError("AI không trả về ảnh")
    _track(org_id, "image", model, usage.input, usage.output or IMAGE_TOKEN_EQUIV)
    return base64.b64decode(b64)


def tts(org_id: str, text_: str) -> bytes | None:
    """Giọng đọc AI (giọng có sẵn của dịch vụ, không nhân bản giọng người thật). None khi mock hoặc chưa cấu hình AI_TTS_MODEL"""
    model = settings().AI_TTS_MODEL
    if is_mock() or not model:
        return None
    _check_quota(org_id)
    audio = _provider().speech(model=model, text=text_)
    _track(org_id, "tts", model, -(-len(text_) // 4), 0)
    return audio
