# Amir AI

Phase 1 foundation for a local-first, memory-driven personal agent. The current milestone deliberately focuses on one reliable boundary: a provider-independent Python client for an externally managed `llama-server`.

## Current status

Implemented:

- Environment-backed, validated settings (`LLM_*`).
- OpenAI-compatible `llama-server` provider using `httpx`.
- `/health` and `/models` checks.
- Synchronous chat completion and SSE streaming.
- Explicit connection, request, context-limit, and malformed-tool-call errors.
- Bounded transient retries for non-streaming requests.
- Typed normalized chat results and tool calls.
- Unit tests using an in-memory HTTP transport; no model download required.
- Windows setup and health-check scripts.

Not yet implemented: orchestration, task checkpoints, memory layers, research adapters, tools, UI, and skill promotion. Those will be added only after this inference boundary is verified against the real local server.

## Environment findings

The development machine currently exposes:

- Python 3.11.9 through `python`; Python 3.13.14 through `py`.
- NVIDIA GeForce GTX 1050 Ti, 4096 MiB, driver 576.15.
- llama.cpp `1.2.0-dev`, build `13412`, at `D:\local-model\llama.cpp`.
- Local model: `D:\local-model\models\Qwen3.5-4B-Q4_K_M.gguf` (existing file; this project does not download it).
- The observed local launcher uses `127.0.0.1:8080`, model alias `qwen3.5-4b`, `-ngl auto`, and context 4096. The repository does not require this model alias; it is only the currently observed local runtime.

Compatibility is not claimed solely from filenames. The next verification step is to query the running server's `/health`, `/models`, and a small chat request. The provider defaults to a 4096-token client setting, while the server may be configured independently.

## Quick start (Windows)

1. Start the already-installed server using your existing launcher, if it is not already running:

   ```powershell
   & D:\local-model\start-llama.cmd
   ```

2. Create the Python environment and install this project (does not download a model):

   ```powershell
   .\scripts\setup.ps1
   .\.venv\Scripts\Activate.ps1
   Copy-Item .env.example .env
   ```

3. Set the model alias to the value returned by `http://127.0.0.1:8080/v1/models` if needed. The supplied launcher uses:

   ```dotenv
   LLM_BASE_URL=http://127.0.0.1:8080/v1
   LLM_MODEL=qwen3.5-4b
   ```

4. Check the provider connection:

   ```powershell
   .\scripts\health-check.ps1
   ```

5. Send one prompt:

   ```powershell
   python -m app "Say hello in one sentence."
   ```

The Python client never starts or stops llama-server and never downloads model files.

## Development

```powershell
uv sync --extra dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

If `uv` is not used, an equivalent virtual environment can be created with Python 3.11 and the dependencies in `pyproject.toml`.

## Architecture boundary

```text
local llama-server (external process)
          ^
          | OpenAI-compatible HTTP / SSE
          v
app.inference.llama_cpp.LlamaCppProvider
          ^
          | app.inference.ModelProvider protocol
          v
future orchestrator / agents / verification / memory
```

The provider is intentionally not an agent. It does not interpret objectives, execute tools, store memory, or claim that a task is complete. Those responsibilities belong to later, independently testable layers.

## Safety and limitations

- The application binds no network server in Phase 1.
- No command execution or filesystem mutation tool is exposed to the model.
- No credentials are persisted; `LLM_API_KEY` is only read from environment settings.
- No model compatibility, speed, VRAM fit, or token rate is promised before a real run on this machine.
- The current `llama-server` build and model are existing local assets and are not modified by this repository.
