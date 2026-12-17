# Changelog

## Unreleased

### Phase 2 — durable task foundation

- Added structured operational JSON logging with context IDs, redaction, exception preservation, and rotating files.
- Added read-only local inference diagnostics.
- Added append-only schema-versioned JSONL event storage with fsync, locking, tail recovery, backup, and restore.
- Added typed task lifecycle states, explicit transition validation, event replay, and optimistic concurrency checks.
- Added atomic resumable task checkpoints with conservative interrupted-operation decisions.
- Added disk-backed reliability tests for persistence, corruption, restart reconstruction, concurrency, duplicate IDs, redaction, rotation, and inconsistent history rejection.

### Added

- Provider-independent inference contracts and local llama-server adapter.
- Health/model discovery, SSE streaming, bounded retries, and explicit error types.
- Application-owned model metadata/capability profile and in-memory model registry.
- Windows setup and health diagnostics.
- Unit tests and architecture/configuration/testing/security documentation.

### Changed

- Model selection is no longer forced to a Qwen or `local-model` default.
- Unconfigured model selection resolves only when llama-server advertises exactly one model.
- Optional reasoning parameters are omitted unless explicitly configured.
- Empty API keys are omitted instead of sending `Bearer None`.

### Not implemented yet

Agent orchestration, memory, executable tools, deterministic verification, recovery controller, learning, skills, research, and UI remain planned phases. Durable task state and checkpoints are implemented in this release.
