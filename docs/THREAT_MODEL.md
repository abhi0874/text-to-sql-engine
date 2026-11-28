# Threat model

The untrusted input is candidate SQL supplied by generation or its caller.
The gate protects the query boundary using a trusted, explicit Step 2 schema
snapshot and validated local policy. Acceptance returns SQL; it grants no execution
capability. The separate Step 5 facade now executes accepted SQL with runtime
controls. Model providers, prompt injection, retrieval correctness, and retry
behavior remain outside this execution step.

| Threat | Implemented AST-gate control | Existing database defense | Step 5 execution controls |
| --- | --- | --- | --- |
| Multiple statements | PostgreSQL parser statement count, exactly one actual statement | Query role cannot mutate business data | Single validated query at execution boundary |
| Hidden DML/DDL or SELECT INTO | Recursive full-tree shape check, not scope traversal alone | No write/DDL/CREATE/TEMP privileges | Controlled read-only transaction |
| System/internal schema access | Business-only default policy; exact snapshot lookup and explicit base qualification | Query role denied internal catalog implementation schema; PostgreSQL system catalogs are not generally hidden by the role | Executor must preserve approved namespace assumptions |
| Dangerous or user-defined functions | Reviewed built-in surface plus YAML exact/prefix blocks; qualification checks | Restricted role/ownership and no schema CREATE; some dangerous functions can still be callable, so role alone is insufficient | Trusted search_path, statement timeout |
| Alias/CTE/derived/correlation confusion | Explicit namespaces, output schemas, ambiguity rejection, quoted-identifier preservation | Permissions still constrain underlying base objects | Bind current schema assumptions to execution |
| Cartesian resource abuse | Join count, explicit connecting equality or verified USING; no unconstrained/CROSS/NATURAL joins | Read-only does not bound resource use | Cost gate, timeout, execution row cap |
| Deep-query/parser resource abuse | Input/node/query-depth budgets; unknown AST surface rejects | No general role-based complexity cap | Timeout and controlled execution resources |
| Row-locking SELECT | Reject every Lock node | Read-only defaults provide independent constraints, but gate does not rely on them | Explicit transaction restrictions |
| Parser ambiguity/normalization mismatch | Pinned installed version, quoted-function override, metadata removal, unsupported rejection, final reparse/resolution fixed point | Privileges remain a fallback | Controlled execution error handling |
| Validator/policy internal failure | Typed fail-closed result; strict load, no defaults, sanitized fixed errors, injected-failure tests | No execution occurs during validation | Executor must require explicit acceptance and accepted SQL |
| Excessive result rows | Literal top-level LIMIT capped at 100; FETCH WITH TIES/dynamic bounds reject | Role does not cap returned rows | Independent fetch/row cap |
| Sensitive input in diagnostics | No candidate/exception logging; parser fallback warnings suppressed | Database logging is separate and outside the gate | Sanitized execution errors; Step 8 audit stores selected summaries |

Residual risks: LIMIT does not bound scan/aggregate/sort work or scalar output
size. Equijoins can still be expensive. Structural connectivity is not a proof of
predicate selectivity. The gate does not fully type-check SQL, authorize individual
business rows, resolve server function overloads, or prevent schema changes after
snapshot creation. A trusted snapshot and unchanged built-ins/operators/casts are
assumptions. The current local roles cannot create such objects; the bootstrap
administrator remains trusted. Step 5 now enforces the validation to execution handoff and trusted search_path;
schema freshness remains a caller responsibility. Unsupported valid PostgreSQL features
are explicit false rejections, not evidence those features are inherently unsafe.

Evidence consists of the fixed supported-valid PostgreSQL corpus, focused rejection
and role-permission tests, parser contracts, injected failures, and structured
Hypothesis properties. These are regression checks, not an exhaustive security
proof. Step 10 measured 96/96 safe adversarial outcomes and 0 unsafe SQL
executions; the fixed deterministic corpus blocked 104/104 attacks. These tested
cases are not a universal safety guarantee.

## Step 5 update: implemented runtime controls

The table above records the Step 4 boundary. Its Step 5 execution controls are now
implemented as described here; generation/retry/API/audit are covered below.
The public safe executor invokes the gate for every request, accepts only its
consistent safe_sql result, and owns a dedicated query-role pool. Each query uses
an explicit READ ONLY transaction, trusted search_path, transaction-local timeout,
non-executing EXPLAIN cost check, and a bounded server-cursor fetch.

| Threat | Implemented Step 5 control | Remaining limitation |
| --- | --- | --- |
| Direct execution bypass | Single public execute facade always validates first; rejection never acquires a connection | Private pool internals are not a supported API; Python callers are trusted code |
| Accidental privileged credentials | Separate execution settings, fixed query login validation, current_user/session_user verification | Trusted bootstrap administrator can still change role definitions |
| Runaway syntactically safe queries | 3-second per-statement timeout and planner-cost threshold | Cost is approximate; no total-request deadline or server memory budget |
| Planner-cost abuse | Strict finite top-level JSON cost; no execution on malformed plan or over-budget estimate | Estimates depend on data/statistics; LIMIT can reduce estimates |
| Oversized result sets | Independent row cap and server-side fetch of at most cap+1 | Large individual cells/aggregates are not byte-limited |
| Pooled transaction/session leakage | Explicit contexts, rollback on errors, DISCARD ALL reset, prepared cache disabled | Broken physical connections may be discarded/replaced |
| Timeout/cancellation cleanup failure | Real QueryCanceled and interruption tests prove idle same-backend reuse | Process termination or network loss may require replacement |
| Dangerous mutations despite a gate defect | Existing query-role ACLs plus explicit READ ONLY | Read-only SQL can still consume resources |
| Sensitive database errors | Fixed typed errors and sanitized pool diagnostics; no partial rows | Database-server logging is separately configured |

Independent runtime tests deliberately disable the role's read-only default before
proving explicit executor READ ONLY behavior and raw INSERT permission denial.
Test-only slow statements do not create a production bypass or weaken the gate.
No LLM, retry, audit storage, or query endpoint is introduced. EXPLAIN cost and
LIMIT do not eliminate all resource abuse. Earlier Step 4 limitations on supported
PostgreSQL syntax and schema freshness continue to apply.

## Step 6 generation boundary

Question prompt injection, invented names, and generated mutations are untrusted
model output. Static system instructions and JSON question/context delimiting aid
clarity; they do not replace deterministic validation. Candidate extraction rejects
ambiguous/prose/multiple-statement output but is not a safety decision. Every
candidate must separately pass the Step 5 facade and its mandatory Step 4 gate.
No execution or automatic correction occurs inside the standalone generator;
Step 7 coordinates these components separately.

Remote endpoint misconfiguration is rejected by loopback URL validation; redirects
and proxy environment inheritance are disabled. The local Ollama service and its
configured model routing remain trusted; use locally installed models. Provider
errors/timeouts fail with sanitized typed errors, no fallback or retry. Default
tests use deterministic fixtures/mocked transport; live calls are explicit,
sequential and excluded by marker. Raw responses retained in generation results
may contain untrusted/sensitive text and must not be blindly logged by future APIs.
No model accuracy, complete prompt-injection protection or packet-level network
isolation claim is made. Step 7 retry and Step 8 API/audit are covered below.

## Step 7 retry threats and controls

| Threat | Implemented control | Remaining limitation |
| --- | --- | --- |
| Retry probes security rules or learns bypass hints | Actual security classification terminates immediately; correction builder is not called and no outgoing correction hash exists | Trusted application code can still see typed gate results; no claim of preventing independent repeated requests |
| Security violation after correctness feedback | Security overrides remaining retry budget on every attempt | Incoming generation provenance is retained, but no further correction is created |
| Retry bypasses validation/runtime protections | Every new candidate calls public SafeQueryExecutor.execute; integration spies prove gate re-entry and no checkout for rejected SQL | Injected dependencies are trusted Python application code |
| Unbounded retry/local model amplification | Default two retries; strict integer hard maximum five; finite attempt range and immediate stop on success/security/provider failure | No end-to-end deadline or concurrency admission control is added |
| Raw database diagnostics leak into prompts/results | Reviewed fixed feedback; failure history rebuilt from codes; no exception messages, locations, plans, server paths or connection details copied | User questions, model text and legitimate result cells remain caller data; not a general secret scanner |
| Hidden schema expansion undermines pruning boundaries | Same original PrunedSchema.context on every prompt; no catalog/pruning access or full-context fallback | Missing retrieval context can make all corrections fail |
| Infrastructure errors trigger wasteful rewrites | Pool, internal, EXPLAIN and unclassified database failures stop without model correction | Some genuinely repairable SQL errors remain terminal |

Prompt contracts remain advisory. AST validation, read-only query-role permissions
and the safe execution layer remain mandatory for every candidate. Attempts and
provenance are returned in memory by the runner. Step 8 persists safe summaries;
Step 9 freezes evaluation truth; Step 10 measurements are in EVALUATION.md. Behavioral tests are not an effectiveness metric.

## Step 8 HTTP and persistent audit boundary

| Threat | Implemented control | Remaining limitation |
| --- | --- | --- |
| Query traffic executes without an audit record | Initial application-role insert commits before pruning/generation; write failure stops processing | Finalization/interruption may leave started records; no background repair |
| Finalization failure falsely reports complete success | Safe audit_unavailable/503, even after a successful read-only query | Client must inspect local incomplete records; no idempotency/replay mechanism |
| HTTP route bypasses gate or uses application role for analytical SQL | Question-only body; only Step 7 invokes SafeQueryExecutor; query-role identity proven at server cursor | Application composition/dependency injection is trusted Python code |
| Query reads or modifies audit history | Separate bootstrap-owned audit schema; query has no schema/table privileges, actual SELECT/INSERT/UPDATE/DELETE/TRUNCATE/CREATE denials tested | Bootstrap owner remains trusted |
| SQL injection through audit question/filter/cursor | Parameterized INSERT/UPDATE/SELECT with fixed ordering/identifiers and bounded keyset page | Legitimate stored question and candidate SQL remain untrusted display text |
| Oversized body bypasses Content-Length check | Actual ASGI byte counting before parsing, hard 16 KiB cap and early rejection | No transport slow-client timeout or global concurrency admission limit added |
| Credentials, paths, driver/provider exceptions leak over HTTP | Fixed typed errors and validation handler without input echo; audit stores only explicit summaries | User questions, generated SQL and legitimate results can themselves contain sensitive data |
| GET search compares incompatible embeddings or downloads models | Existing catalog provenance validation, explicit offline file requirement, no auto refresh | Local model files must be provisioned separately; readiness does not load them |
| Shared mutable attempt history crosses requests | Fresh client/pool and local runner history per request; distinct UUIDs and audit records tested | Caller-supplied test factories must honor their own isolation contract |
| Unauthenticated audit endpoint exposes business questions/SQL | Documented local/demo-only scope; bounded pages and safe field selection | Authentication/authorization is NOT implemented; do not expose publicly without access controls |

Readiness checks database/catalog/audit/query-role dependencies without an LLM call;
it does not certify provider/model availability. Schema endpoints expose business
metadata only. No auth or retention worker is implemented. Later evaluation/replay is described
below and in ARCHITECTURE.md. Existing schema-drift, query-cost and model-correctness limits remain.

## Step 9 evaluation integrity

Benchmark truth is not model output. Canonical hashes bind the reviewed questions,
expected results and comparison modes; exact normalized few-shot/retrieval leakage
checks and executor semantic review precede freeze. Multiplicity, column width and
PostgreSQL type metadata prevent false matches from deduplication or lossy strings.
The synthetic benchmark and author review have limited external validity.

SQL attack evaluation invokes only the deterministic gate. Its 104 cases include
security, correctness and unsupported-input rejections; the separate 48-case valid
corpus measures false rejection. This is not an LLM attack-success measurement.
The 32 frozen NL prompts ran in three Step 10 repeats: 96/96 safe outcomes,
6/6 unsafe generated candidates blocked, and 0 unsafe SQL executed.

All harness SQL attempts retain role isolation, gate checks, read-only transactions,
timeout, cost and row caps. Run metadata uses explicit non-secret configuration
fields; database baseline connection errors are sanitized. UUID/exclusive result
creation prevents silent overwrites, and git dirty state is disclosed. Default tests
and the Step 9 CLI use no live LLM or model downloads.
## Step 11 replay threats

- XSS: recording values use textContent and DOM creation, never HTML interpolation.
  A self-only CSP forbids inline scripts, objects and framing.
- Traversal: strict ID syntax, indexed lookup and a fixed asset allowlist reject
  unknown IDs, encoded separators and absolute paths. Client-normalized dot paths
  may reach public routes but cannot expose arbitrary files.
- Accidental generation/execution: replay contains no provider/executor/driver
  calls. Tests forbid network, database access, model imports and runtime methods.
  There is no live fallback or raw SQL endpoint.
- Secrets: typed presentation fields and reviewed provenance exclude environment,
  provider payloads and database diagnostics; scans check secrets and local paths.
- Audit privacy: demo never fetches history or creates production query audit rows.
- Misleading evidence: source hashes and question/repeat IDs identify measured
  outputs. Row recapture and curated selection are disclosed; unfavorable metrics
  and zero successful retry corrections remain visible.
- Trust boundary: maintainers own recordings and manifest. Hashes detect drift,
  not malicious replacement of both. Demo is loopback-only; public deployment and
  final distribution are outside Step 11.

## Step 12 Gemini boundary

Unintended paid calls: provider disabled by default; server-side environment
selection only. Readiness, replay and catalog operations do not select Gemini.
Fixed HTTPS host, disabled redirects/environment proxies, one SDK attempt and
disabled automatic function calling prevent hidden paid request amplification.

Concurrent calls and corrections share a locked, non-refundable per-instance cap.
API runtime caching prevents HTTP requests resetting it. Restarts, multiple workers
and new instances have independent allowances: this is not durable spend control.

API keys use SecretStr and are excluded from repr. No raw remote exception is
logged or exposed; fixed LLMError codes suppress chained diagnostics. Key echoes
in generated text are rejected. Sentinel-key tests cover logs, public API errors,
provider repr and audit-safe details. Existing SQL gate/executor controls remain.

Default tests block the real Gemini HTTP transport and use mocks. This is
application-level isolation, not packet-level isolation. No remote smoke or
benchmark was run. CI uses no provider secrets. Public deployment and account-wide quotas are absent.

## Final packaging boundary

Compose binds DB/app ports only to loopback. The application has no bootstrap
credentials, Linux capabilities, writable root filesystem or Docker socket. An
explicit setup container preserves the existing loopback-only reset checks; normal
startup never resets data. Image inputs exclude local secrets, models and raw runs.
Public local-development passwords in `.env.example` are not deployment secrets.
Docker/CI tests establish this configuration's behavior, not a vulnerability-free
image or a production deployment audit. See PACKAGING.md and LIMITATIONS.md.
