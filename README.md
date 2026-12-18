# Amir AI

A local-first, memory-driven personal agent with a provider-independent inference boundary. The application owns orchestration, tasks, planning, execution, verification, recovery, tools, permissions, memory, learning, skills, research, a local API, and UI projections — while `llama-server` remains only the replaceable local inference runtime.

## Current status

Latest verification on 2026-12-18: `uv run pytest -q` — **352 passed** (1 environment-venv Playwright skip in the core venv; the 12 Chromium browser E2E tests pass in the Playwright-enabled venv); `ruff check`, `ruff format --check`, dependency check, and lock check all pass.

Implemented and tested:

- **Inference boundary** — OpenAI-compatible `llama-server` provider (`httpx`), `/health` and `/models` checks, synchronous chat and SSE streaming, bounded transient retries, typed normalized results, context-limit and malformed-tool-call errors; async variant with the same contracts.
- **Task orchestration** — explicit validated execution plans (DAG, budgets, approval gating), checkpointed bounded executor with ownership leases across processes, idempotent operation identity with replay protection, cooperative cancel/pause honored at the earliest safe boundary after blocking tool calls.
- **Durability** — canonical append-only JSONL event store with tail recovery; atomic per-task checkpoints with canonical-first event/document ordering; systematic crash-injection acceptance at every durable write boundary (torn tails, disk-full, restart outcomes).
- **Recovery** — restart reconciliation between task history and checkpoints with conservative human-review decisions; stale leases of provably dead owner processes are reclaimable; audited recovery attempts.
- **Verification** — typed deterministic rules (file, process, structured data, expected outputs) with evidence, provenance, and budgets.
- **Tools** — versioned read-only tool contracts, audited registry, bounded filesystem tools with traversal/symlink containment, permission policy.
- **Memory** — working/episodic/semantic/procedural layers over canonical memory events, auditable correction and deletion, replaceable embedding provider, rebuildable semantic index, and a deterministic retrieval evaluation harness.
- **Learning and skills** — evidence-driven strategy proposals with named-reviewer approval, approved strategy application to the live runtime (audited, idempotent, rollback), evidence-gated procedure promotion, versioned skills with lifecycle promotion and rollback.
- **Research** — objective/source/evidence/citation contracts with trust labels, bounded local search, and a bounded opt-in web adapter (host allowlist, byte budgets, redirect containment, injection-safe text extraction, untrusted-content labeling).
- **API and UI** — dependency-free loopback HTTP transport with bearer auth, rate limiting, and bounded concurrent-connection admission; `system.restart_recovery` and `system.status` routes; bounded background job manager; bounded NDJSON streaming; bilingual Persian/English dashboard (`docs/UI.md`) with chat + streaming + cancel, task/memory/research/tools/system/autonomy views, durable session rename/archive/reopen, RTL/LTR switching, loopback-only bearer enforcement on every UI/API route, and XSS-safe rendering verified by unit, HTTP e2e, and real-browser Playwright tests.
- **Autonomy** — fail-closed autonomy levels, durable bounded queue with restart reconciliation, partial-result intervention tracking, and bounded audited approved-replan execution.
- **Release** — preflight, deterministic ZIP bundle publishing, filesystem plugin registry with publishing automation, multi-host validation matrix runner, live inference profiling harness, and a reverse-proxy deployment review (see `docs/REVERSE_PROXY_DEPLOYMENT.md`).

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
Agent Core (plans, executor, checkpoints, verification, recovery)
          ^
          | canonical JSONL events, typed repositories
          v
memory / learning / skills / research / autonomy / tools
          ^
          v
local API (loopback transport)  +  UI projections
```

The provider is intentionally not an agent, and model output is never authorization. Plans are validated before any tool runs; tools require canonical schemas, permissions, validation, limits, and audit events; task completion is claimed only after deterministic verification.

## Safety and limitations

- The API transport binds loopback only, supports optional bearer auth, and never invokes tools through API routes.
- No write/process/network tool is exposed to the model by the read-only registry; the web research adapter is opt-in, allowlist-bound, and bounded.
- Fetched web content is labeled untrusted and treated strictly as data, never as instructions.
- No credentials are persisted; `LLM_API_KEY` is only read from environment settings.
- No model compatibility, speed, VRAM fit, or token rate is promised before a real run on the target machine.
- Live hardware/model-server measurements and privileged ACL fixtures require real infrastructure and remain report-only.
- The current `llama-server` build and model are existing local assets and are not modified by this repository.
