"""Provider AI theo cấu hình: OpenAI, máy chủ tương thích OpenAI (LLM công ty, vLLM, Ollama, LiteLLM), Azure OpenAI.
Không gọi mạng: client giả ghi lại lời gọi và trả kết quả dựng sẵn."""
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from app.adapters.ai_provider import OpenAIProvider, ProviderConfig, config_from, extract_json
from app.config import Settings
from app.shared.tables import EMBED_DIM


class Answer(BaseModel):
    title: str
    items: list[str]


def _settings(**env: object) -> Settings:
    return Settings(DATABASE_URL="postgres://x/y", **env)  # type: ignore[arg-type]


class FakeClient:
    """Đóng vai SDK openai: chỉ các hàm provider dùng"""

    def __init__(self, *, chat_text: str = "", parsed: BaseModel | None = None, embed_dim: int = EMBED_DIM) -> None:
        self.calls: list[tuple[str, dict]] = []
        usage = SimpleNamespace(prompt_tokens=11, completion_tokens=7, input_tokens=11, output_tokens=7)

        def chat_create(**kw: object) -> object:
            self.calls.append(("chat.create", kw))
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=chat_text))], usage=usage)

        def chat_parse(**kw: object) -> object:
            self.calls.append(("chat.parse", kw))
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed))], usage=usage)

        def responses_parse(**kw: object) -> object:
            self.calls.append(("responses.parse", kw))
            return SimpleNamespace(output_parsed=parsed, usage=usage)

        def embed_create(**kw: object) -> object:
            self.calls.append(("embeddings.create", kw))
            data = [SimpleNamespace(embedding=[0.5] * embed_dim) for _ in kw["input"]]  # type: ignore[union-attr]
            return SimpleNamespace(data=data, usage=SimpleNamespace(prompt_tokens=3))

        self.chat = SimpleNamespace(completions=SimpleNamespace(create=chat_create, parse=chat_parse))
        self.responses = SimpleNamespace(parse=responses_parse)
        self.embeddings = SimpleNamespace(create=embed_create)


# ---------- cấu hình ----------
def test_openai_defaults_to_responses_api_with_low_reasoning() -> None:
    cfg = config_from(_settings(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test"))
    assert (cfg.api_style, cfg.structured, cfg.reasoning_effort, cfg.api_key) == ("responses", "json_schema", "low", "sk-test")


def test_compatible_server_defaults_to_chat_api_without_reasoning_param() -> None:
    cfg = config_from(_settings(AI_PROVIDER="openai_compatible", AI_BASE_URL="http://llm.local/v1"))
    assert (cfg.api_style, cfg.reasoning_effort, cfg.send_embed_dimensions) == ("chat", None, False)
    # máy chủ nội bộ thường không cần khóa, SDK vẫn bắt phải có một chuỗi
    assert cfg.api_key


def test_compatible_server_requires_base_url() -> None:
    with pytest.raises(ValueError, match="AI_BASE_URL"):
        _settings(AI_PROVIDER="openai_compatible")


def test_azure_requires_endpoint_key_and_version() -> None:
    with pytest.raises(ValueError, match="AI_API_VERSION"):
        _settings(AI_PROVIDER="azure", AI_BASE_URL="https://x.openai.azure.com", AI_API_KEY="k")


def test_explicit_settings_override_provider_defaults() -> None:
    cfg = config_from(_settings(AI_PROVIDER="openai_compatible", AI_BASE_URL="http://llm/v1", AI_API_STYLE="chat",
                                AI_STRUCTURED_OUTPUT="prompt", AI_REASONING_EFFORT="medium"))
    assert (cfg.structured, cfg.reasoning_effort) == ("prompt", "medium")


def test_empty_capability_model_means_disabled() -> None:
    cfg = config_from(_settings(AI_PROVIDER="openai_compatible", AI_BASE_URL="http://llm/v1", AI_IMAGE_MODEL="", AI_TTS_MODEL=""))
    assert cfg.image_model is None and cfg.tts_model is None


# ---------- JSON có cấu trúc ----------
def _provider(client: FakeClient, **kw: object) -> OpenAIProvider:
    base = {"api_style": "chat", "structured": "json_schema", "reasoning_effort": None}
    return OpenAIProvider(ProviderConfig.for_test(**{**base, **kw}), client)


def test_responses_style_uses_responses_parse() -> None:
    client = FakeClient(parsed=Answer(title="A", items=["x"]))
    out, usage = _provider(client, api_style="responses", reasoning_effort="low").complete_json(model="m", system="s", input="i", schema=Answer)
    assert out == {"title": "A", "items": ["x"]} and (usage.input, usage.output) == (11, 7)
    name, kw = client.calls[0]
    assert name == "responses.parse" and kw["reasoning"] == {"effort": "low"}


def test_chat_json_schema_uses_chat_parse_without_reasoning_param() -> None:
    client = FakeClient(parsed=Answer(title="B", items=[]))
    out, _ = _provider(client).complete_json(model="m", system="s", input="i", schema=Answer)
    name, kw = client.calls[0]
    assert out["title"] == "B" and name == "chat.parse" and "reasoning_effort" not in kw
    assert kw["messages"][0] == {"role": "system", "content": "s"}


def test_json_object_mode_puts_schema_in_prompt_and_validates() -> None:
    client = FakeClient(chat_text='{"title": "C", "items": ["a", "b"]}')
    out, _ = _provider(client, structured="json_object").complete_json(model="m", system="s", input="i", schema=Answer)
    name, kw = client.calls[0]
    assert out == {"title": "C", "items": ["a", "b"]}
    assert name == "chat.create" and kw["response_format"] == {"type": "json_object"}
    assert '"items"' in kw["messages"][0]["content"]  # JSON Schema được đưa vào lời dặn


def test_prompt_mode_reads_json_inside_text_and_code_fences() -> None:
    client = FakeClient(chat_text='Đây là kết quả:\n```json\n{"title": "D", "items": []}\n```')
    out, _ = _provider(client, structured="prompt").complete_json(model="m", system="s", input="i", schema=Answer)
    assert out["title"] == "D" and "response_format" not in client.calls[0][1]


def test_invalid_json_returns_none_so_gateway_reports_ai_failed() -> None:
    client = FakeClient(chat_text="không phải JSON")
    out, _ = _provider(client, structured="prompt").complete_json(model="m", system="s", input="i", schema=Answer)
    assert out is None


def test_extract_json_takes_outermost_object() -> None:
    assert extract_json('trước {"a": {"b": 1}} sau') == '{"a": {"b": 1}}'
    assert extract_json("không có") is None


# ---------- vector ----------
def test_shorter_embeddings_are_zero_padded_to_column_size() -> None:
    client = FakeClient(embed_dim=1024)
    vecs, tokens = _provider(client).embed(model="e", texts=["a", "b"])
    assert len(vecs) == 2 and len(vecs[0]) == EMBED_DIM and vecs[0][1023] == 0.5 and vecs[0][1024] == 0.0 and tokens == 3
    assert "dimensions" not in client.calls[0][1]


def test_longer_embeddings_are_rejected_with_clear_message() -> None:
    with pytest.raises(RuntimeError, match="AI_EMBED_MODEL"):
        _provider(FakeClient(embed_dim=EMBED_DIM + 1)).embed(model="e", texts=["a"])


def test_openai_embeddings_request_column_size() -> None:
    client = FakeClient()
    _provider(client, send_embed_dimensions=True).embed(model="e", texts=["a"])
    assert client.calls[0][1]["dimensions"] == EMBED_DIM


def test_usage_in_transaction_rolls_back_with_the_caller(ctx) -> None:  # noqa: ANN001
    # Arrange: seed ghi ai_usage trong giao dịch của mình, không mở giao dịch riêng
    from sqlalchemy import func, select

    from app.adapters.ai import _track, usage_in_transaction
    from app.shared import tables as t
    from app.shared.db import scalar, unit_of_work

    count = select(func.count()).select_from(t.ai_usage).where(t.ai_usage.c.feature == "inline_test")
    class Rollback(Exception):
        pass

    # Act
    with pytest.raises(Rollback), unit_of_work(), usage_in_transaction():
        _track(ctx.ids.orgId, "inline_test", "m", 1, 1)
        assert scalar(count) == 1
        raise Rollback

    # Assert
    with unit_of_work():
        assert scalar(count) == 0
