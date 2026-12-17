# Active Context

## Current Work Focus
Stabilize the independent Phase 1 inference boundary and audit it against the Amir AI architecture before building persistence or Agent Core.

## Recent Changes
- Added provider-neutral model metadata/capability types.
- Added application-owned model registry with GGUF validation.
- Removed the mandatory `local-model` default.
- Made optional reasoning parameters opt-in instead of sending them by default.
- Recorded real llama-server startup/loading behavior in DEVELOPMENT_STATUS.md.

## Next Steps
- Run tests/lint after the registry changes.
- Add structured diagnostics and then versioned event/checkpoint persistence.

