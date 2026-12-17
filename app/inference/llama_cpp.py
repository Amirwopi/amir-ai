"""OpenAI-compatible llama-server provider.

The provider talks to llama-server over HTTP and does not embed or launch the
llama.cpp engine. It intentionally keeps response normalization small so the
orchestrator can remain independent of llama.cpp details.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

import httpx

from app.config import Settings, get_settings

from .base import ChatMessage, ChatResult, ModelCapabilities, ModelInfo, ToolCall
from .errors import (
    ContextLimitError,
    ProviderConfigurationError,
    ProviderConnectionError,
    ProviderRequestError,
    ToolCallError,
)

_CONTEXT_TERMS = ("context", "prompt too long", "maximum sequence", "token limit")


class LlamaCppProvider:
    """Client for llama-server's OpenAI-compatible HTTP surface."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> "LlamaCppProvider":
        await self._get_client()
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.aclose()

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            timeout = httpx.Timeout(
                self.settings.timeout,
                connect=self.settings.connect_timeout,
            )
            self._client = httpx.AsyncClient(
                base_url=self.settings.base_url,
                headers={
                    **(
                        {"Authorization": f"Bearer {self.settings.api_key}"}
                        if self.settings.api_key
                        else {}
                    ),
                    "Content-Type": "application/json",
                },
                timeout=timeout,
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and self._owns_client:
            await self._client.aclose()
            self._client = None

    async def health(self) -> bool:
        try:
            response = await self._request("GET", "/health", retry_server_errors=False)
        except ProviderRequestError as exc:
            if exc.status_code in {404, 429, 500, 502, 503, 504}:
                return False
            raise
        return response.status_code == 200

    async def available_models(self) -> list[str]:
        response = await self._request("GET", "/models")
        payload = self._json_or_error(response)
        data = payload.get("data", [])
        if not isinstance(data, list):
            raise ProviderRequestError("/models returned an invalid data field")
        result: list[str] = []
        for item in data:
            if isinstance(item, Mapping) and isinstance(item.get("id"), str):
                result.append(item["id"])
        return result

    async def get_model_info(self, model: str | None = None) -> ModelInfo:
        response = await self._request("GET", "/models")
        payload = self._json_or_error(response)
        data = payload.get("data", [])
        if not isinstance(data, list):
            raise ProviderRequestError("/models returned an invalid data field")
        selected = model or self.settings.model
        item = next(
            (
                candidate
                for candidate in data
                if isinstance(candidate, Mapping)
                and isinstance(candidate.get("id"), str)
                and (selected is None or candidate["id"] == selected)
            ),
            None,
        )
        if item is None:
            if selected is None and len(data) == 1 and isinstance(data[0], Mapping):
                item = data[0]
            else:
                raise ProviderConfigurationError(
                    f"model {selected!r} is not advertised by llama-server"
                )
        raw_meta = item.get("meta", {})
        meta = raw_meta if isinstance(raw_meta, Mapping) else {}
        raw_capabilities = item.get("capabilities", [])
        capabilities = set(raw_capabilities) if isinstance(raw_capabilities, list) else set()
        context_length = meta.get("n_ctx")
        parameter_count = meta.get("n_params")
        return ModelInfo(
            identifier=str(item["id"]),
            alias=(item.get("aliases") or [None])[0],
            architecture=str(item.get("owned_by")) if item.get("owned_by") else None,
            parameter_count=parameter_count if isinstance(parameter_count, int) else None,
            context_length=context_length if isinstance(context_length, int) else None,
            capabilities=ModelCapabilities(
                chat="completion" in capabilities,
                streaming=True,
                structured_json=False,
                native_tool_calling=False,
                vision="multimodal" in capabilities,
                context_length=context_length if isinstance(context_length, int) else None,
            ),
            raw=dict(item),
        )

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        top_p: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        model = await self._resolve_model()
        payload = self._payload(
            messages,
            model=model,
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
            tools=tools,
            stream=False,
        )
        response = await self._request("POST", "/chat/completions", json=payload)
        body = self._json_or_error(response)
        return self._parse_result(body)

    async def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float | None = None,
        top_p: float | None = None,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> AsyncIterator[str]:
        model = await self._resolve_model()
        payload = self._payload(
            messages,
            model=model,
            temperature=temperature,
            top_p=top_p,
            max_tokens=max_tokens,
            tools=tools,
            stream=True,
        )
        client = await self._get_client()
        try:
            async with client.stream("POST", "/chat/completions", json=payload) as response:
                if response.status_code >= 400:
                    body = await response.aread()
                    self._raise_response_error(response.status_code, body)
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        event = json.loads(data)
                    except json.JSONDecodeError as exc:
                        raise ProviderRequestError(
                            "llama-server returned malformed SSE JSON"
                        ) from exc
                    for text in self._stream_text(event):
                        yield text
        except httpx.TimeoutException as exc:
            raise ProviderConnectionError("llama-server streaming request timed out") from exc
        except httpx.RequestError as exc:
            raise ProviderConnectionError(f"llama-server streaming request failed: {exc}") from exc

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        retry_server_errors: bool = True,
    ) -> httpx.Response:
        client = await self._get_client()
        attempts = self.settings.max_retries + 1 if retry_server_errors else 1
        for attempt in range(attempts):
            try:
                response = await client.request(method, path, json=json)
            except httpx.TimeoutException as exc:
                if attempt + 1 == attempts:
                    raise ProviderConnectionError("llama-server request timed out") from exc
                await asyncio.sleep(0.05 * (attempt + 1))
                continue
            except httpx.RequestError as exc:
                if attempt + 1 == attempts:
                    raise ProviderConnectionError(f"llama-server request failed: {exc}") from exc
                await asyncio.sleep(0.05 * (attempt + 1))
                continue
            if response.status_code >= 500 and attempt + 1 < attempts:
                await asyncio.sleep(0.05 * (attempt + 1))
                continue
            if response.status_code >= 400:
                body = await response.aread()
                self._raise_response_error(response.status_code, body)
            return response
        raise ProviderConnectionError("llama-server request failed after retries")

    async def _resolve_model(self) -> str:
        if self.settings.model:
            advertised = await self.available_models()
            if self.settings.model not in advertised:
                raise ProviderConfigurationError(
                    f"configured model {self.settings.model!r} is not advertised by llama-server"
                )
            return self.settings.model
        info = await self.get_model_info()
        return info.identifier

    def _payload(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        temperature: float | None,
        top_p: float | None,
        max_tokens: int | None,
        tools: list[dict[str, Any]] | None,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [message.model_dump(exclude_none=True) for message in messages],
            "temperature": self.settings.temperature if temperature is None else temperature,
            "top_p": self.settings.top_p if top_p is None else top_p,
            "max_tokens": self.settings.max_tokens if max_tokens is None else max_tokens,
            "stream": stream,
        }
        if tools:
            payload["tools"] = tools
        if self.settings.reasoning_effort is not None:
            payload["reasoning_effort"] = self.settings.reasoning_effort
        return payload

    @staticmethod
    def _json_or_error(response: httpx.Response) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProviderRequestError(
                "llama-server returned invalid JSON", status_code=response.status_code
            ) from exc
        if not isinstance(payload, dict):
            raise ProviderRequestError("llama-server returned a non-object JSON response")
        return payload

    @classmethod
    def _raise_response_error(cls, status_code: int, body: bytes) -> None:
        text = body.decode("utf-8", errors="replace")
        lowered = text.lower()
        message = text[:500] or f"HTTP {status_code}"
        if status_code in (400, 413) and any(term in lowered for term in _CONTEXT_TERMS):
            raise ContextLimitError(message, status_code=status_code)
        raise ProviderRequestError(message, status_code=status_code)

    @staticmethod
    def _parse_result(payload: dict[str, Any]) -> ChatResult:
        try:
            choice = payload["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderRequestError("llama-server returned an invalid chat response") from exc
        if not isinstance(message, Mapping):
            raise ProviderRequestError("chat response message is not an object")
        tool_calls = LlamaCppProvider._parse_tool_calls(message.get("tool_calls", []))
        content = message.get("content", "")
        if content is None:
            content = ""
        if not isinstance(content, str):
            raise ProviderRequestError("chat response content is not text")
        return ChatResult(
            model=payload.get("model"),
            content=content,
            finish_reason=choice.get("finish_reason"),
            tool_calls=tool_calls,
            usage=payload.get("usage", {}) if isinstance(payload.get("usage", {}), dict) else {},
            raw=payload,
        )

    @staticmethod
    def _parse_tool_calls(raw_calls: Any) -> list[ToolCall]:
        if raw_calls is None:
            return []
        if not isinstance(raw_calls, list):
            raise ToolCallError("tool_calls must be a list")
        parsed: list[ToolCall] = []
        for raw in raw_calls:
            if not isinstance(raw, Mapping):
                raise ToolCallError("each tool call must be an object")
            function = raw.get("function")
            if not isinstance(function, Mapping) or not isinstance(function.get("name"), str):
                raise ToolCallError("tool call is missing function.name")
            arguments = function.get("arguments", {})
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError as exc:
                    raise ToolCallError("tool call arguments are not valid JSON") from exc
            if not isinstance(arguments, dict):
                raise ToolCallError("tool call arguments must be a JSON object")
            call_id = raw.get("id")
            if not isinstance(call_id, str) or not call_id:
                raise ToolCallError("tool call is missing id")
            parsed.append(ToolCall(id=call_id, name=function["name"], arguments=arguments))
        return parsed

    @staticmethod
    def _stream_text(event: dict[str, Any]) -> list[str]:
        try:
            choices = event.get("choices", [])
            if not choices:
                return []
            delta = choices[0].get("delta", {})
            content = delta.get("content", "")
        except (AttributeError, IndexError, TypeError) as exc:
            raise ProviderRequestError("llama-server returned an invalid SSE event") from exc
        return [content] if isinstance(content, str) and content else []
