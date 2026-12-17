# Troubleshooting

## `ProviderConnectionError`

Confirm the external server is running and bound to the configured endpoint:

```powershell
Invoke-RestMethod http://127.0.0.1:8080/health
Invoke-RestMethod http://127.0.0.1:8080/v1/models
```

The Python client does not start the server. Check `D:\local-model\start-llama.cmd` and the server console for model-loading errors.

## Empty or unexpected model list

Set `LLM_MODEL` to an exact ID returned by `/v1/models`. The launcher currently requests the alias `qwen3.5-4b`, but the server response is authoritative.

## Context-limit error

Reduce prompt history or `LLM_MAX_TOKENS`, or restart the external server with a smaller/larger context appropriate for available memory. Do not treat a larger context as free: measure it on the target machine.

## GPU out-of-memory

This project does not choose offload layers and does not alter the server command. Adjust the existing launcher conservatively, close GPU-heavy applications, and record the actual result. A successful process start is not proof that the model is fully GPU-resident.

## Malformed tool call

The provider rejects missing IDs, missing function names, non-object arguments, and invalid JSON arguments. This is intentional. A future executor must validate tool schemas and permissions before execution.

## No model download

The repository scripts do not download model files. `scripts/setup.ps1` installs Python package dependencies only; the model remains an externally managed local asset under `D:\local-model`.
