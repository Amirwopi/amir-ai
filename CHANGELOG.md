# Changelog

## Unreleased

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

Agent orchestration, durable tasks/checkpoints, memory, tools, verification, recovery, learning, skills, research, and UI remain planned phases.
