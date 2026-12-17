"""Validated environment-backed settings for the local runtime."""

from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuration that is safe to pass to an inference provider.

    llama-server is intentionally an external process. These settings configure
    the client but never cause a model or server to be launched implicitly.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="LLM_",
        extra="ignore",
        case_sensitive=False,
    )

    base_url: str = "http://127.0.0.1:8080/v1"
    api_key: str | None = None
    model: str | None = None
    context_size: int = Field(default=4096, ge=256, le=1_048_576)
    timeout: float = Field(default=120.0, gt=0)
    connect_timeout: float = Field(default=10.0, gt=0)
    max_retries: int = Field(default=2, ge=0, le=10)
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    top_p: float = Field(default=0.9, gt=0.0, le=1.0)
    max_tokens: int = Field(default=512, ge=1)
    reasoning_effort: str | None = None
    n_threads: int = Field(default=0, ge=0)
    n_gpu_layers: str = "auto"

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise ValueError("base_url must use http:// or https://")
        return value

    @field_validator("model", "api_key")
    @classmethod
    def normalize_optional_model_or_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return one process-wide immutable-by-convention settings snapshot."""

    return Settings()
