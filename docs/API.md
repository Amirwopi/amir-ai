# Phase 1 API

```python
from app.config import Settings
from app.inference import ChatMessage, LlamaCppProvider

settings = Settings(
    base_url="http://127.0.0.1:8080/v1",
    model="qwen3.5-4b",
)

async with LlamaCppProvider(settings) as provider:
    if not await provider.health():
        raise RuntimeError("llama-server is not ready")
    result = await provider.chat([
        ChatMessage(role="user", content="Say hello in one sentence."),
    ])
    print(result.content)
```

Streaming:

```python
async for chunk in provider.stream_chat(messages):
    print(chunk, end="", flush=True)
```

The public contract is `ModelProvider` in `app/inference/base.py`; orchestration should depend on that protocol rather than `LlamaCppProvider` directly.
