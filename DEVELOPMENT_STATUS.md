# Development Status

## Current phase

**Phase 1 — independent inference foundation (in progress).**

## Baseline audit

- Repository was not a Git repository and contained no application source before this work; only placeholder `memory-bank/` files existed.
- Python: `python` resolves to 3.11.9; the project environment uses Python 3.11.15 through uv.
- Hardware: GTX 1050 Ti, 4096 MiB, driver 576.15; 16 GB system RAM and i7-6700K were documented in the local setup notes.
- Existing local runtime: `D:\local-model\llama.cpp\llama-server.exe`, build `13412` / `1.2.0-dev`.
- Existing model asset: `D:\local-model\models\Qwen3.5-4B-Q4_K_M.gguf`; no model was downloaded or modified by this repository.
- No external LLM provider or 9router dependency exists in runtime code.

## Implemented

- `app/config/settings.py`: validated `LLM_*` settings; model selection is optional rather than a hardcoded Qwen/local alias.
- `app/inference/base.py`: provider-independent messages, results, model metadata, capability profiles, and protocol.
- `app/inference/llama_cpp.py`: local llama-server health, model discovery, model metadata, non-streaming chat, SSE streaming, bounded retries, response/tool-call validation, and explicit failures.
- `app/inference/model_registry.py`: application-owned aliases, local GGUF file checks, active model selection, and runtime verification state.
- `app/inference/errors.py`: connection, configuration, request, context, and tool-call errors.
- `app/__main__.py`: minimal local smoke CLI.
- Windows scripts: `scripts/setup.ps1` installs Python dependencies only; `scripts/health-check.ps1` checks health/models and does not start the server.
- Tests: settings, response parsing, SSE, health/model routes, context errors, connection errors, and tool-call validation.
- Documentation: README, architecture, API, troubleshooting, and implementation plan.

## Verification

- `uv sync --extra dev`: passed; created `.venv` and installed project/dev dependencies. This downloaded Python packages only, not GGUF/model files.
- `uv run pytest`: **8 passed** before the model-registry extension; rerun after current changes is pending.
- `uv run ruff check .`: passed before the current model-registry extension; rerun after current changes is pending.
- `uv run ruff format --check .`: passed before the current model-registry extension; rerun after current changes is pending.
- Real local runtime audit: after startup, `/health` returned 200, `/v1/models` advertised `qwen3.5-4b`, and a real provider completion returned HTTP 200 and parsed content in approximately 1 second. During model loading the server correctly returned 503 for approximately 23 seconds; the health script reports this as not ready rather than claiming success.

## Known limitations

- Agent Core, task state machine, checkpoints, memory, tools, verification engine, recovery controller, learning, skills, research, API/UI, and benchmarks are not implemented yet.
- The current model registry is in-memory; durable model configuration is planned.
- Capability detection is conservative. Native tool calling and structured JSON are not inferred merely from an OpenAI-compatible endpoint.
- The current CLI does not wait through server startup and does not yet present friendly structured diagnostics.
- The provider sends only broadly supported chat parameters by default. Optional `reasoning_effort` is sent only when explicitly configured, but runtime support still needs a capability check before enabling it.
- The working tree is not under Git; no commit or remote push was performed.

## Next concrete actions

1. Rerun tests and lint after registry changes.
2. Add structured diagnostics and startup-state handling (`unavailable`, `loading`, `ready`, `inference_failed`).
3. Implement canonical append-only event records before task orchestration.
4. Add a finite-state task model and durable checkpoints.
