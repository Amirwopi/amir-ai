# Phase 1 Architecture

## Scope

Phase 1 proves the external inference boundary only. It is intentionally smaller than the final autonomous-agent architecture so that later claims can be grounded in working interfaces and tests.

## Components

### `app.config.settings.Settings`

Loads and validates `LLM_*` environment variables. It contains endpoint, timeout, retry, sampling, and runtime-hint values. It does not launch a process and does not inspect or download model files.

### `app.inference.base.ModelProvider`

A narrow protocol for health checks, model discovery, synchronous chat, and streaming chat. Future providers can implement it without changing orchestration code.

### `app.inference.llama_cpp.LlamaCppProvider`

Uses the documented OpenAI-compatible HTTP surface of llama-server:

- `GET /health`
- `GET /models`
- `POST /chat/completions`

The configured base URL normally ends in `/v1`, so these become `/v1/health`, `/v1/models`, and `/v1/chat/completions`. The provider normalizes responses into Pydantic models and rejects malformed tool calls instead of passing them into a future executor.

### Error policy

- Transport/timeouts become `ProviderConnectionError`.
- HTTP failures become `ProviderRequestError`.
- recognizable context overflow failures become `ContextLimitError`.
- malformed model tool calls become `ToolCallError`.
- non-streaming requests retry a bounded number of times for connection failures and HTTP 5xx responses.
- streaming requests are not replayed automatically because replaying a partially emitted response can duplicate output.

## Verified vs. pending

Verified locally by inspection:

- The machine has a local llama.cpp build at `D:\local-model\llama.cpp`.
- The executable reports build `13412`.
- A local Qwen GGUF file exists at `D:\local-model\models\Qwen3.5-4B-Q4_K_M.gguf`.
- The configured launcher targets localhost port 8080.

Pending live verification:

- Server health and model-list response while the server is running.
- Actual chat-template behavior and tool-call compatibility for this exact GGUF/build.
- Context behavior at 4096/8192.
- Real generation latency, CPU/RAM/VRAM usage, and GPU offload level.

No model compatibility or performance conclusion should be inferred from the file name alone.

## Next boundary

After live provider verification, add a task state machine around this provider. The state machine should persist task identity and phase transitions before adding tools or long-term memory. This gives recovery and verification a durable foundation without coupling them to the model client.
