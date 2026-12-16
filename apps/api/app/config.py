"""Cấu hình đọc từ biến môi trường (file .env ở thư mục gốc repo)."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

API_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = API_DIR.parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    NODE_ENV: str = "development"
    DATABASE_URL: str
    PORT: int = 4100
    WEB_ORIGIN: str = "http://localhost:5194"
    SESSION_DAYS: int = 14
    STORAGE_DIR: str = "./storage"
    # Nhà cung cấp AI (xem docs/AI-PROVIDERS.md):
    # openai | openai_compatible (LLM công ty, vLLM, Ollama, LiteLLM…) | azure | mock (giả lập, không cần key)
    AI_PROVIDER: Literal["openai", "openai_compatible", "azure", "mock"] = "mock"
    AI_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None  # tên cũ, vẫn đọc khi AI_API_KEY trống
    AI_BASE_URL: str | None = None
    AI_API_VERSION: str | None = None  # chỉ Azure
    # Để trống thì tự chọn theo nhà cung cấp: openai dùng responses + reasoning low; các loại khác dùng chat, không gửi reasoning
    AI_API_STYLE: Literal["responses", "chat"] | None = None
    # json_schema: máy chủ ép đúng schema; json_object: chỉ ép ra JSON; prompt: dặn trong lời nhắc rồi tự đọc JSON
    AI_STRUCTURED_OUTPUT: Literal["json_schema", "json_object", "prompt"] = "json_schema"
    AI_REASONING_EFFORT: Literal["none", "low", "medium", "high"] | None = None
    AI_TIMEOUT_SECONDS: float = 120
    AI_MODEL: str = "gpt-5.4-mini"
    AI_MODEL_STRONG: str = "gpt-5.4"
    # Để trống một model thì tắt tính năng đó: vector dùng bản băm tại chỗ, ảnh dùng ảnh thay thế, video không có giọng đọc
    AI_EMBED_MODEL: str = "text-embedding-3-small"
    AI_TTS_MODEL: str = "gpt-4o-mini-tts"
    AI_TTS_VOICE: str = "alloy"
    AI_IMAGE_MODEL: str = "gpt-image-2"
    # OCR tại chỗ cho PDF scan / ảnh (docs/STUDIO.md §4): tesseract | off. Cần cài: brew install tesseract tesseract-lang
    OCR_ENGINE: Literal["tesseract", "off"] = "tesseract"
    OCR_LANG: str = "vie+eng"
    OCR_DPI: int = 300
    TESSERACT_CMD: str = "tesseract"
    # Giới hạn tài liệu nguồn
    SOURCE_MAX_MB: int = 50
    SOURCE_MAX_PAGES: int = 500
    # Bản demo: bỏ màn đăng nhập, đổi vai bằng một cú bấm. Mặc định bật khi không phải production
    DEMO_MODE: Literal["true", "false"] | None = None
    # Email thông báo: smtp (máy dev dùng Mailpit), console (in ra log), memory (test), off
    MAIL_TRANSPORT: Literal["smtp", "console", "memory", "off"] = "smtp"
    SMTP_HOST: str = "127.0.0.1"
    SMTP_PORT: int = 1025
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_TLS: bool = False
    MAIL_FROM: str = "LMS Studio <no-reply@studio.local>"
    # LMS công ty nhận gói qua API. Để trống thì chỉ tải gói về
    LMS_API_URL: str = "http://127.0.0.1:5196/lms-api"
    LMS_API_TOKEN: str = ""
    LMS_NAME: str = "LMS công ty"
    # Trình học đóng trong gói SCORM (build từ apps/web)
    SCORM_PLAYER_DIR: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "Settings":
        key = self.ai_api_key
        if self.AI_PROVIDER == "openai" and not key:
            raise ValueError("AI_PROVIDER=openai cần AI_API_KEY (hoặc OPENAI_API_KEY)")
        if self.AI_PROVIDER == "openai_compatible" and not self.AI_BASE_URL:
            raise ValueError("AI_PROVIDER=openai_compatible cần AI_BASE_URL, ví dụ http://llm.congty.local/v1")
        if self.AI_PROVIDER == "azure" and not (self.AI_BASE_URL and key and self.AI_API_VERSION):
            raise ValueError("AI_PROVIDER=azure cần AI_BASE_URL (endpoint), AI_API_KEY và AI_API_VERSION")
        return self

    @property
    def ai_api_key(self) -> str | None:
        return self.AI_API_KEY or self.OPENAI_API_KEY

    @property
    def sqlalchemy_url(self) -> str:
        url = self.DATABASE_URL
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @property
    def storage_root(self) -> Path:
        p = Path(self.STORAGE_DIR)
        return p if p.is_absolute() else (API_DIR / p).resolve()

    @property
    def scorm_player_dir(self) -> Path:
        return Path(self.SCORM_PLAYER_DIR) if self.SCORM_PLAYER_DIR else (API_DIR.parent / "web" / "dist-scorm")


@lru_cache
def settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def demo_mode(s: Settings | None = None) -> bool:
    s = s or settings()
    return s.DEMO_MODE == "true" if s.DEMO_MODE else s.NODE_ENV != "production"
