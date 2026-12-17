# Amir AI Threat Model

## Executive summary

Amir AI is a local-first Python application with a loopback-only API, append-only JSONL state, read-only filesystem tools, external-but-optional llama-server inference, bounded autonomy, and a dependency-free browser shell. The highest-risk areas are authorization and browser/API exposure if loopback assumptions are weakened, filesystem containment and symlink handling, process-boundary failures, and treating model/research content as instructions. Existing controls are strong for local use, but cross-process authorization, broader network exposure, and release/dependency validation remain material gaps.

## Scope and assumptions

- **In scope:** `app/api/`, `app/autonomy/`, `app/hardening/`, `app/tools/`, `app/research/`, `app/persistence/`, `app/observability/`, `app/ui/`, and configuration in `app/config/`.
- **Runtime model:** local Windows-compatible Python application; the API binds to loopback by contract and llama-server is an independently managed optional process.
- **Data sensitivity:** prompts, task history, memory, research evidence, audit events, and optional configured credentials may be sensitive.
- **Exposure assumption:** intended exposure is one local operator, not an internet-facing multi-tenant deployment. If that changes, the risk ranking increases substantially.
- **Out of scope:** host OS compromise, malicious Python dependencies already installed by the operator, physical access, GitHub account compromise, and provider-side llama-server vulnerabilities.
- **Open questions:** whether multiple local users share the host; whether the API is ever reverse-proxied; whether allowed filesystem roots can contain secrets or untrusted symlinks. The application now rejects multi-user/public deployment profiles and requires bearer auth for reverse-proxy validation, but TLS/origin/CSRF controls remain external proxy responsibilities.

## System model

### Primary components

- **API/service boundary:** typed Pydantic requests, optional bearer authorization, rate limiting, loopback-only host policy, audit events, task/memory/research/tool/session routes. Evidence: `app/api/models.py:ApiConfig`, `app/api/service.py:LocalApiService`.
- **Loopback transport/browser shell:** standard-library HTTP server serving `/v1/dispatch`, `/v1/stream`, `/v1/ui`, and static UI assets. Evidence: `app/api/transport.py:ApiLifecycle`, `app/ui/browser.py:BROWSER_HTML`.
- **Canonical state:** append-only JSONL with file locking, fsync, duplicate-record checks, and incomplete-tail recovery. Evidence: `app/persistence/jsonl.py:JsonlRecordStore`.
- **Read-only tools:** explicit-root filesystem resolution, symlink containment, bounded reads, typed contracts, and audited registry invocation. Evidence: `app/tools/filesystem.py:FilesystemPolicy`, `app/tools/registry.py:ToolRegistry`.
- **Autonomy:** policy evaluation, durable queue/scheduler/coordination, reconciliation, and proposal-only replanning. Evidence: `app/autonomy/queue.py`, `app/autonomy/scheduler.py`, `app/autonomy/coordination.py`.
- **Process boundary:** child-process execution with explicit success/failure/crash/timeout/cancellation outcomes. Evidence: `app/hardening/process.py:IsolatedProcessRunner`.

### Data flows and trust boundaries

- **Browser/local client → loopback API:** JSON requests, session text, bearer token, task and memory selectors over HTTP. Loopback binding, typed schemas, request limits, optional bearer auth, and audit events apply. Evidence: `app/api/models.py:ApiRequest`, `app/api/transport.py:ApiLifecycle`.
- **API → JSONL stores:** task, memory, research, queue, group, session, and audit records cross a local filesystem boundary. Pydantic validation, append-only writes, locks, fsync, and duplicate detection apply. Evidence: `app/persistence/jsonl.py:JsonlRecordStore`.
- **Tool contract → filesystem:** caller-supplied paths cross into local file reads. Explicit roots, lexical containment, resolved containment, symlink escape rejection, encoding and byte limits apply. Evidence: `app/tools/filesystem.py:FilesystemPolicy.resolve`, `ReadTextFileArgs`.
- **API/autonomy → child process:** picklable callable and bounded control signals cross a process boundary. Parent timeout/cancellation and explicit child outcome checks apply; abnormal exit produces no result. Evidence: `app/hardening/process.py:IsolatedProcessRunner.run`.
- **Provider/research content → application logic:** model output and research evidence are untrusted data. Structured contracts and bounded research storage apply; content must not independently authorize tools or policy. Evidence: `app/inference/base.py:ModelProvider`, `app/research/summary.py`.

#### Diagram

```mermaid
flowchart TD
  B["Local browser or client"] --> A["Loopback API"]
  A --> S["Typed application services"]
  S --> J["Append only JSONL"]
  S --> F["Explicit root filesystem tools"]
  S --> P["Isolated child process"]
  S --> M["Optional local model provider"]
  M --> S
  R["Untrusted research content"] --> S
```

## Assets and security objectives

| Asset | Why it matters | Security objective (C/I/A) |
|---|---|---|
| Bearer token and provider API key configuration | Unauthorized local API/provider use | C/I |
| Task, memory, session, and research JSONL | Prompts, private context, workflow integrity | C/I/A |
| Files under allowed roots | May contain source code or secrets | C/I |
| Autonomy queue and policy state | Controls future work and recovery | I/A |
| Audit events | Accountability and incident investigation | I/A |
| Local model/provider endpoint | Inference availability and prompt confidentiality | C/A |
| Browser shell and release artifacts | User trust and code integrity | I/A |

## Attacker model

### Capabilities

- A local unprivileged process or browser page able to send requests to a loopback port.
- A caller able to submit malformed JSON, oversized payloads, traversal paths, untrusted research text, or model-shaped content.
- A compromised or misconfigured local provider returning arbitrary text or malformed structured output.

### Non-capabilities

- No assumed host administrator access, arbitrary filesystem write access, or ability to alter installed Python dependencies.
- No assumed remote access unless an operator deliberately reverse-proxies or changes the loopback binding.
- No assumption that model output is trusted or authorized.

## Entry points and attack surfaces

| Surface | How reached | Trust boundary | Notes | Evidence |
|---|---|---|---|---|
| `/v1/dispatch` | Local HTTP POST | Client → API | Typed route/payload, auth/rate limits | `app/api/transport.py` |
| `/v1/stream` | Local HTTP POST | Client → provider adapter | Bounded NDJSON stream | `app/api/streaming.py` |
| `/v1/ui` and static shell | Browser/local HTTP | Browser → UI transport | Session operations and rendered text | `app/api/transport.py`, `app/ui/browser.py` |
| Filesystem tools | Registered tool call | Tool → filesystem | Explicit roots and bounded reads | `app/tools/filesystem.py` |
| JSONL files | Runtime persistence | Application → local disk | Locking, fsync, schema validation | `app/persistence/jsonl.py` |
| Child process runner | Internal callable boundary | Parent → child | Spawn, timeout, crash classification | `app/hardening/process.py` |
| Model/research inputs | Provider/search result | Untrusted content → application | Must remain data, not authority | `app/research/`, `app/inference/` |

## Top abuse paths

1. A local malicious page sends requests to the loopback API; if bearer auth is disabled or leaked, it reads or mutates sessions and task state.
2. An attacker submits traversal or symlink paths to a filesystem tool; a containment regression exposes files outside configured roots.
3. A provider returns tool-shaped model text; an integration mistakenly treats it as authorization and invokes a tool without an application-owned plan.
4. A child process hangs or exits abnormally; a caller incorrectly treats missing output as success and advances durable state.
5. A malformed or replayed JSONL record is accepted; task, queue, or audit projections diverge from canonical history.
6. A reverse proxy exposes the loopback transport remotely; absent TLS/origin/session controls allow token theft, cross-user access, or destructive API use.

## Threat model table

| Threat ID | Threat source | Prerequisites | Threat action | Impact | Impacted assets | Existing controls (evidence) | Gaps | Recommended mitigations | Detection ideas | Likelihood | Impact severity | Priority |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TM-001 | Local web page/process | API reachable and auth disabled/leaked | Read or mutate API state through loopback | Data disclosure or workflow tampering | Sessions, tasks, memory, token-backed operations | Loopback-only host, optional bearer auth, rate limits; `app/api/models.py`, `service.py` | No browser origin/CSRF policy; optional auth can be unset | Require bearer token for sensitive deployments; add origin/CSRF defense if browser use expands; never expose directly beyond loopback | Audit 401/429 and sensitive route access; alert on unexpected client IDs | Medium | High | high |
| TM-002 | Path attacker | Filesystem tool registered and attacker controls path | Use traversal, absolute path, or symlink escape | Read secrets/source outside allowed roots | Local files | Explicit roots, lexical and resolved containment; `app/tools/filesystem.py:FilesystemPolicy.resolve` | TOCTOU and host filesystem semantics remain | Re-resolve immediately before open; consider directory handles/sandboxing for higher-risk roots | Audit path errors and repeated escape attempts | Medium | High | high |
| TM-003 | Malicious provider/model output | Model output reaches an executor integration | Encode tool/policy instructions in content | Unauthorized tool use or policy bypass | Tools, autonomy state, external side effects | Explicit application-owned plans and typed tool registry; `app/tools/registry.py`, `app/autonomy/policy.py` | Provider adapter alone cannot enforce every downstream integration | Require plan ID/approval/capability checks at every executor boundary; reject unbound tool calls | Audit model-to-tool correlation and denied policy decisions | Medium | High | high |
| TM-004 | Crashed/hung child | Process runner used for work | Exhaust resources or cause caller to accept absent output | Availability or integrity compromise | Compute, queue/task state | Spawn isolation, timeout, terminate/kill, explicit outcome; `app/hardening/process.py` | Resource quotas and OS sandboxing are limited | Add CPU/memory/job-count quotas and persist outcome before state advancement | Track timeout/crash/cancel rates and orphan processes | Medium | High | high |
| TM-005 | Disk corruption/replay | Attacker or crash affects JSONL boundary | Inject duplicate/malformed/reordered records | Projection integrity or audit loss | All durable state | Pydantic schema, duplicate IDs, locks, fsync, tail recovery; `app/persistence/jsonl.py` | No cryptographic tamper evidence | Restrict file permissions; add hash-chain or signed snapshots for hostile-disk deployments | Monitor corrupt records, permission changes, and unexpected record counts | Low | High | medium |
| TM-006 | Remote client via misconfiguration | Operator reverse-proxies or changes deployment | Reach local API without transport/origin controls | Remote unauthorized access | API, sessions, memory, tools | Loopback validation, bearer option, and `app/api/exposure.py:validate_api_exposure` reverse-proxy/multi-user/public profile checks | No TLS, CORS, CSRF, or multi-tenant authorization layer | Require bearer auth for proxy use; reject multi-user/public profiles; enforce TLS/origin/CSRF at the proxy and document its trust boundary | Exposure validation report, startup config audit, and network exposure scan in release validation | Low by default / High if exposed | High | high |
| TM-007 | Untrusted research content | Research adapter stores external/local text | Inject instructions or poison summaries | Misleading decisions or unsafe downstream actions | Research evidence, plans | Untrusted-content labeling and bounded local search; `app/research/` | Automatic web isolation and claim adjudication remain limited | Keep content/data boundary explicit; require citations and human review for contradictions | Flag prompt-injection markers and unsupported claims | Medium | Medium | medium |

## Criticality calibration

- **Critical:** compromise of a local or reverse-proxied API yields arbitrary destructive action or credential disclosure. Examples: auth bypass on tool invocation, remote exposure with no authentication, or executing model text as authorization.
- **High:** unauthorized access to private state, filesystem escape, or incorrect success after a crash can compromise integrity or confidentiality. Examples: TM-001 through TM-004.
- **Medium:** poisoning, audit degradation, or targeted resource exhaustion requiring additional local/misconfiguration assumptions. Examples: TM-005 and TM-007.
- **Low:** isolated metadata disclosure or noisy failures without durable integrity impact.

## Focus paths for security review

| Path | Why it matters | Related Threat IDs |
|---|---|---|
| `app/api/models.py` | Loopback/auth/rate-limit contract | TM-001, TM-006 |
| `app/api/service.py` | Authorization and route dispatch | TM-001, TM-003 |
| `app/api/transport.py` | HTTP exposure and browser boundary | TM-001, TM-006 |
| `app/tools/filesystem.py` | Filesystem containment and reads | TM-002 |
| `app/tools/registry.py` | Tool registration and invocation authority | TM-003 |
| `app/hardening/process.py` | Timeout/crash boundary | TM-004 |
| `app/persistence/jsonl.py` | Durable integrity and recovery | TM-005 |
| `app/research/` | Untrusted content handling | TM-007 |
| `app/autonomy/` | Policy, queue, recovery, coordination | TM-003, TM-004 |

## Quality check

- Covered all discovered runtime entry points: dispatch, stream, UI, static assets, filesystem tools, JSONL persistence, child process boundary, and provider/research input.
- Covered each trust boundary in at least one threat.
- Separated runtime behavior from CI/dev tooling; dependency installation and GitHub hosting are out of scope except as release assumptions.
- User clarification was not available; local single-operator loopback deployment is explicitly assumed.
- Assumptions and open questions are listed, especially reverse-proxy exposure and multi-user use.

## Residual risk and next actions

1. Keep the API loopback-only by default and add release validation that rejects or flags exposed binds.
2. Add a security regression suite for auth, traversal/symlink containment, browser-origin behavior, process quotas, and malformed persistence.
3. Add a release checklist covering dependency audit, clean-install test, artifact integrity, and local/remote commit equality.
4. Do not treat this report as proof of penetration-test completeness; reverse-proxy deployments still require external TLS/origin/CSRF verification, and multi-user deployments remain unsupported.
