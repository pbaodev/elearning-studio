"""Provider AI: nói chuyện với máy chủ AI theo cấu hình. Không biết gì về hạn mức hay nghiệp vụ (việc của adapters/ai.py).

Một lớp phục vụ ba loại máy chủ cùng giao thức OpenAI:
- openai: api.openai.com, mặc định Responses API.
- openai_compatible: LLM của công ty, vLLM, Ollama, LiteLLM, TGI… qua AI_BASE_URL, mặc định Chat Completions.
- azure: Azure OpenAI.
Máy chủ không ép được JSON Schema thì dùng AI_STRUCTURED_OUTPUT=json_object hoặc prompt: schema được đưa vào lời dặn và kết quả được kiểm lại bằng pydantic."""
import json
import re
from dataclasses import dataclass, replace
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.shared.tables import EMBED_DIM

ApiStyle = Literal["responses", "chat"]
Structured = Literal["json_schema", "json_object", "prompt"]
EMBED_INPUT_CHARS = 8000
TTS_INPUT_CHARS = 4000
# SDK openai bắt buộc có khóa; máy chủ nội bộ không xác thực thì gửi chuỗi giữ chỗ
NO_KEY = "not-needed"
_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    api_key: str
    base_url: str | None
    api_version: str | None
    api_style: ApiStyle
    structured: Structured
    reasoning_effort: str | None
    timeout: float
    send_embed_dimensions: bool
    embed_model: str | None
    image_model: str | None
    tts_model: str | None
    tts_voice: str

    @classmethod
    def for_test(cls, **kw: Any) -> "ProviderConfig":  # noqa: ANN401
        base = cls("openai_compatible", NO_KEY, "http://test/v1", None, "chat", "json_schema", None, 5, False, "e", None, None, "alloy")
        return replace(base, **kw)


def config_from(s: Settings) -> ProviderConfig:
    is_openai = s.AI_PROVIDER == "openai"
    style: ApiStyle = s.AI_API_STYLE or ("responses" if is_openai else "chat")
    # "none" = không gửi tham số reasoning (máy chủ không hỗ trợ sẽ báo lỗi nếu gửi)
    effort = s.AI_REASONING_EFFORT or ("low" if is_openai else "none")
    return ProviderConfig(
        provider=s.AI_PROVIDER, api_key=s.ai_api_key or NO_KEY, base_url=s.AI_BASE_URL, api_version=s.AI_API_VERSION,
        api_style=style, structured=s.AI_STRUCTURED_OUTPUT, reasoning_effort=None if effort == "none" else effort, timeout=s.AI_TIMEOUT_SECONDS,
        send_embed_dimensions=s.AI_PROVIDER in ("openai", "azure"),
        embed_model=s.AI_EMBED_MODEL or None, image_model=s.AI_IMAGE_MODEL or None, tts_model=s.AI_TTS_MODEL or None, tts_voice=s.AI_TTS_VOICE,
    )


def build_client(cfg: ProviderConfig) -> Any:  # noqa: ANN401 - client của SDK openai
    if cfg.provider == "azure":
        from openai import AzureOpenAI
        return AzureOpenAI(api_key=cfg.api_key, azure_endpoint=cfg.base_url, api_version=cfg.api_version, timeout=cfg.timeout, max_retries=2)
    from openai import OpenAI
    return OpenAI(api_key=cfg.api_key, base_url=cfg.base_url, timeout=cfg.timeout, max_retries=2)


@dataclass(frozen=True)
class Usage:
    input: int
    output: int


def _usage(r: object, inp: str, out: str) -> Usage:
    u = getattr(r, "usage", None)
    return Usage(int(getattr(u, inp, 0) or 0), int(getattr(u, out, 0) or 0))


def extract_json(text: str) -> str | None:
    """Lấy object JSON từ chữ model trả về: trong khối ``` nếu có, không thì từ { đầu tiên tới } cuối cùng"""
    fenced = _FENCE.search(text)
    body = fenced.group(1) if fenced else text
    start, end = body.find("{"), body.rfind("}")
    return body[start:end + 1] if 0 <= start < end else None


def _schema_hint(schema: type[BaseModel]) -> str:
    return ("\n\nChỉ trả về DUY NHẤT một object JSON hợp lệ theo JSON Schema dưới đây, không kèm lời giải thích. "
            f"Mọi khóa trong schema đều phải có mặt; giá trị không có thì để null.\n{json.dumps(schema.model_json_schema(), ensure_ascii=False)}")


class OpenAIProvider:
    def __init__(self, cfg: ProviderConfig, client: Any) -> None:  # noqa: ANN401
        self.cfg = cfg
        self.client = client

    def complete_json(self, *, model: str, system: str, input: str, schema: type[BaseModel]) -> tuple[dict | None, Usage]:  # noqa: A002
        """Trả (dict đã kiểm theo schema, token); dict None khi model trả sai định dạng"""
        if self.cfg.api_style == "responses" and self.cfg.structured == "json_schema":
            extra = {"reasoning": {"effort": self.cfg.reasoning_effort}} if self.cfg.reasoning_effort else {}
            r = self.client.responses.parse(model=model, instructions=system, input=input, text_format=schema, **extra)
            parsed = r.output_parsed
            return (parsed.model_dump() if parsed is not None else None), _usage(r, "input_tokens", "output_tokens")
        return self._chat_json(model, system, input, schema)

    def _chat_json(self, model: str, system: str, input_: str, schema: type[BaseModel]) -> tuple[dict | None, Usage]:
        extra = {"reasoning_effort": self.cfg.reasoning_effort} if self.cfg.reasoning_effort else {}
        if self.cfg.structured == "json_schema":
            r = self.client.chat.completions.parse(model=model, messages=_messages(system, input_), response_format=schema, **extra)
            parsed = r.choices[0].message.parsed
            return (parsed.model_dump() if parsed is not None else None), _usage(r, "prompt_tokens", "completion_tokens")
        if self.cfg.structured == "json_object":
            extra["response_format"] = {"type": "json_object"}
        r = self.client.chat.completions.create(model=model, messages=_messages(system + _schema_hint(schema), input_), **extra)
        return _validate(r.choices[0].message.content or "", schema), _usage(r, "prompt_tokens", "completion_tokens")

    def embed(self, *, model: str, texts: list[str]) -> tuple[list[list[float]], int]:
        extra = {"dimensions": EMBED_DIM} if self.cfg.send_embed_dimensions else {}
        r = self.client.embeddings.create(model=model, input=[x[:EMBED_INPUT_CHARS] for x in texts], **extra)
        return [_fit(d.embedding, model) for d in r.data], int(getattr(r.usage, "prompt_tokens", 0) or 0)

    def image(self, *, model: str, prompt: str) -> tuple[str | None, Usage]:
        r = self.client.images.generate(model=model, size="1536x1024", quality="medium", n=1, prompt=prompt)
        return (r.data[0].b64_json if r.data else None), _usage(r, "input_tokens", "output_tokens")

    def speech(self, *, model: str, text: str) -> bytes:
        r = self.client.audio.speech.create(model=model, voice=self.cfg.tts_voice, input=text[:TTS_INPUT_CHARS], response_format="mp3")
        return r.read() if hasattr(r, "read") else r.content


def _messages(system: str, input_: str) -> list[dict]:
    return [{"role": "system", "content": system}, {"role": "user", "content": input_}]


def _validate(text: str, schema: type[BaseModel]) -> dict | None:
    raw = extract_json(text)
    if raw is None:
        return None
    try:
        return schema.model_validate_json(raw).model_dump()
    except ValidationError:
        return None


def _fit(v: list[float], model: str) -> list[float]:
    """Cột vector cố định EMBED_DIM chiều. Vector ngắn hơn được thêm số 0 (không đổi cosine); dài hơn thì báo lỗi"""
    if len(v) > EMBED_DIM:
        raise RuntimeError(f"AI_EMBED_MODEL={model} trả vector {len(v)} chiều, lớn hơn cột {EMBED_DIM} chiều. Chọn model nhỏ hơn hoặc model hỗ trợ tham số dimensions.")
    return v + [0.0] * (EMBED_DIM - len(v))
