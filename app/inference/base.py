"""Provider-independent inference contracts."""

from collections.abc import AsyncIterator, Sequence
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class ModelCapabilities(BaseModel):
    """Capabilities verified for one selected model/runtime combination."""

    chat: bool = True
    streaming: bool = False
    structured_json: bool = False
    native_tool_calling: bool = False
    vision: bool = False
    context_length: int | None = Field(default=None, ge=1)
    max_output_tokens: int | None = Field(default=None, ge=1)
    reasoning_effort: bool = False


class ModelInfo(BaseModel):
    """Runtime metadata and an explicit capability profile."""

    identifier: str
    alias: str | None = None
    architecture: str | None = None
    parameter_count: int | None = None
    context_length: int | None = None
    capabilities: ModelCapabilities = Field(default_factory=ModelCapabilities)
    raw: dict[str, Any] = Field(default_factory=dict)


class ChatMessage(BaseModel):
    """A minimal OpenAI-compatible chat message."""

    model_config = ConfigDict(extra="allow")

    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None
    tool_call_id: str | None = None


class ToolCall(BaseModel):
    """Validated model-generated tool invocation."""

    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ChatResult(BaseModel):
    """Normalized non-streaming response from a provider."""

    model: str | None = None
    content: str = ""
    finish_reason: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    usage: dict[str, Any] = Field(default_factory=dict)
    raw: dict[str, Any] = Field(default_factory=dict)


class ModelProvider(Protocol):
    """Provider boundary used by future orchestration code."""

    async def health(self) -> bool: ...

    async def available_models(self) -> list[str]: ...

    async def get_model_info(self, model: str | None = None) -> ModelInfo: ...

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        top_p: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult: ...

    async def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        top_p: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]: ...
