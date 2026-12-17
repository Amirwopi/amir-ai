# Configuration

The application reads environment variables with the `LLM_` prefix. Copy `.env.example` to `.env` only if local configuration is needed. `.env` is ignored by Git.

| Variable | Default | Meaning |
|---|---:|---|
| `LLM_BASE_URL` | `http://127.0.0.1:8080/v1` | Local llama-server API base URL |
| `LLM_API_KEY` | empty | Optional local server auth token; omitted from requests when empty |
| `LLM_MODEL` | empty | Exact model ID from `/v1/models`; empty is allowed only when exactly one model is advertised |
| `LLM_CONTEXT_SIZE` | `4096` | Application budget hint; actual server context is authoritative |
| `LLM_TIMEOUT` | `120` | Total HTTP timeout in seconds |
| `LLM_CONNECT_TIMEOUT` | `10` | TCP connection timeout in seconds |
| `LLM_MAX_RETRIES` | `2` | Bounded retries for non-streaming transport/5xx failures |
| `LLM_TEMPERATURE` | `0.2` | Sampling value sent to the server |
| `LLM_TOP_P` | `0.9` | Sampling value sent to the server |
| `LLM_MAX_TOKENS` | `512` | Requested output token limit |
| `LLM_REASONING_EFFORT` | empty | Optional; only set after verifying exact runtime/model support |

`LLM_N_THREADS` and `LLM_N_GPU_LAYERS` are currently configuration metadata for future launcher/diagnostic work; the Python provider does not silently restart or reconfigure llama-server.

## Local-only policy

The default endpoint is loopback. The current provider accepts HTTP(S) URLs because llama-server may be configured by the user, but no cloud provider is configured or used. Do not put an API key in a non-local plaintext URL.

## Model selection

The provider queries `/v1/models` before chat. A configured model must be advertised by the server. If no model is configured, the provider selects the only advertised model; if multiple models exist, it raises a configuration error rather than guessing.
