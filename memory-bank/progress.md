# Progress

## What Works
- Python project installs with uv on Python 3.11.
- Local llama-server provider supports health, model discovery, chat, SSE, bounded retries, and explicit errors.
- Real local runtime was verified after model loading: model `qwen3.5-4b`, Q4_K_M GGUF, server context 4096 in the observed run.
- Unit tests and Ruff passed on the initial provider foundation.

## What's Left to Build
- Durable event store, task state/checkpoints, memory layers, retrieval indexes.
- Agent planning/execution/recovery/verification.
- Permissioned tools, research adapters, learning, skills, local API/UI.

## Current Status
Phase 1 is in progress. The repository has a working, model-independent inference boundary but is not yet an autonomous agent. No model files or user data were downloaded, deleted, or overwritten.
