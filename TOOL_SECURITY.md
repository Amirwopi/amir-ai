# Tool Security Status

No executable tool engine is enabled in the current phase. This is intentional: parsed model tool calls are not sufficient authorization to perform an action.

Before adding tools, the application must own:

- canonical action schemas
- tool allowlisting and discovery
- argument validation against the registered tool schema
- risk classification
- user approval for destructive/external actions
- filesystem path boundaries
- command/process timeouts and output limits
- secret redaction
- audit events
- deterministic post-action verification

The current provider only normalizes structural tool calls into `ToolCall` objects. It does not execute them, approve them, or validate them against a tool registry.
