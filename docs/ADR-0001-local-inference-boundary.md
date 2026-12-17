# ADR-0001: Keep local inference behind an application-owned boundary

- **Status:** Accepted
- **Date:** 2026-12-17

## Decision

Amir AI communicates with an externally managed local `llama-server` through the `ModelProvider` protocol and the `LlamaCppProvider` adapter. Agent Core, task state, memory, tools, permissions, verification, recovery, and learning must not depend on llama.cpp HTTP details.

## Context

The target machine uses llama.cpp locally with constrained resources. The model may change, the server may restart, and inference may be unavailable. The application must preserve its own identity and persistent data across those events and must not silently fall back to a cloud LLM.

## Consequences

- Provider requests and response normalization remain isolated in `app/inference`.
- Model IDs and capabilities are runtime/configuration data, not Agent Core assumptions.
- The application can later add another local inference adapter without changing task or memory schemas.
- Real server compatibility must be tested separately from mocked provider unit tests.
- The provider does not start, stop, download, or reconfigure the user's llama-server.
