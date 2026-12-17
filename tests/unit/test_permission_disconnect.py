import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from app.config import Settings
from app.inference import ChatMessage, LlamaCppProvider, ProviderConnectionError
from app.tools.contracts import ToolErrorCode, ToolExecutionError
from app.tools.filesystem import _raise_os_error


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Result(BaseModel):
    model_config = ConfigDict(extra="forbid")


def test_filesystem_permission_error_is_typed_and_fail_closed():
    with pytest.raises(ToolExecutionError) as raised:
        _raise_os_error(PermissionError("denied"), __import__("pathlib").Path("secret.txt"))

    assert raised.value.error.code is ToolErrorCode.PERMISSION_DENIED
    assert "secret.txt" in raised.value.error.message


@pytest.mark.anyio
async def test_provider_disconnect_after_retries_is_explicit():
    class DisconnectTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("server offline", request=request)

    settings = Settings(base_url="http://offline/v1", max_retries=2)
    client = httpx.AsyncClient(transport=DisconnectTransport(), base_url=settings.base_url)
    provider = LlamaCppProvider(settings, client=client)
    try:
        with pytest.raises(ProviderConnectionError, match="request failed"):
            await provider.available_models()
    finally:
        await client.aclose()


@pytest.mark.anyio
async def test_provider_timeout_is_not_reported_as_success():
    class TimeoutTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=request)

    settings = Settings(base_url="http://timeout/v1", max_retries=0)
    client = httpx.AsyncClient(transport=TimeoutTransport(), base_url=settings.base_url)
    provider = LlamaCppProvider(settings, client=client)
    try:
        with pytest.raises(ProviderConnectionError, match="timed out"):
            await provider.chat([ChatMessage(role="user", content="hello")])
    finally:
        await client.aclose()
