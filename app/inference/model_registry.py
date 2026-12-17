"""Model registration and runtime capability validation.

The registry is deliberately an application-owned configuration boundary. It
stores aliases and verified profiles; it does not load GGUF files or start
llama-server.
"""

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from .base import ModelCapabilities, ModelInfo
from .errors import ProviderConfigurationError


class ModelRegistration(BaseModel):
    """A user-selected local model and its explicit runtime profile."""

    model_config = ConfigDict(extra="forbid")

    alias: str = Field(min_length=1)
    identifier: str = Field(min_length=1)
    file_path: Path | None = None
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    context_length: int | None = Field(default=None, ge=1)
    runtime_settings: dict[str, str | int | float | bool] = Field(default_factory=dict)
    verified: bool = False

    def validate_file(self) -> None:
        if self.file_path is None:
            return
        if not self.file_path.is_file():
            raise ProviderConfigurationError(f"model file does not exist: {self.file_path}")
        if self.file_path.suffix.lower() != ".gguf":
            raise ProviderConfigurationError(f"model file is not GGUF: {self.file_path}")

    def apply_runtime_info(self, info: ModelInfo) -> "ModelRegistration":
        if info.identifier != self.identifier:
            raise ProviderConfigurationError(
                f"runtime model {info.identifier!r} does not match {self.identifier!r}"
            )
        self.capabilities = info.capabilities
        self.context_length = info.context_length
        self.verified = True
        return self


class ModelRegistry:
    """In-memory registry; durable persistence will be added with app config storage."""

    def __init__(self) -> None:
        self._models: dict[str, ModelRegistration] = {}
        self._active_alias: str | None = None

    def register(self, model: ModelRegistration) -> None:
        model.validate_file()
        if model.alias in self._models:
            raise ProviderConfigurationError(f"model alias already registered: {model.alias}")
        self._models[model.alias] = model
        if self._active_alias is None:
            self._active_alias = model.alias

    def get(self, alias: str) -> ModelRegistration:
        try:
            return self._models[alias]
        except KeyError as exc:
            raise ProviderConfigurationError(f"unknown model alias: {alias}") from exc

    def select(self, alias: str) -> ModelRegistration:
        model = self.get(alias)
        self._active_alias = alias
        return model

    @property
    def active(self) -> ModelRegistration:
        if self._active_alias is None:
            raise ProviderConfigurationError("no active model is registered")
        return self.get(self._active_alias)

    def list(self) -> list[ModelRegistration]:
        return list(self._models.values())
