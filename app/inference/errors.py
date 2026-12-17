"""Errors raised by inference providers."""


class InferenceError(RuntimeError):
    """Base class for expected inference failures."""


class ProviderConnectionError(InferenceError):
    """The provider could not be reached after configured retries."""


class ProviderConfigurationError(InferenceError):
    """The selected model or runtime configuration is not usable."""


class ProviderRequestError(InferenceError):
    """The provider rejected or could not process a request."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class ContextLimitError(ProviderRequestError):
    """The request exceeds the model/server context budget."""


class ToolCallError(InferenceError):
    """The model returned a tool call that does not satisfy the expected schema."""
