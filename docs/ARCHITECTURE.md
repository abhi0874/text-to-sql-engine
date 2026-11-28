# Architecture

The system converts a natural-language question into bounded, validated read-only
PostgreSQL execution. The separate recorded demo serves typed static artifacts.
The intended runtime is a trusted local machine; public deployment requires the
additional controls described in [LIMITATIONS.md](LIMITATIONS.md).

## Modules and data flow

| Module | Responsibility and boundary |
| --- | --- |
| `seed` | Deterministic synthetic 67-table fixture; explicit loopback-only reset and role/ACL initialization |
| `catalog` | Introspected business metadata, reviewed descriptions, per-object hashes, embedding provenance and atomic incremental refresh |
| `pruning` | pgvector table ranking, bounded FK paths/bridge tables and column selection; stable typed context |
| `llm` | Shared typed request/response protocol; scripted fake, local Ollama and opt-in Gemini adapters |
| `generation` | Versioned system/few-shot prompt and untrusted SQL extraction; no execution |
| `gate` | PostgreSQL AST parser, scope/name resolution, schema/function policy, join/depth/row bounds and reparse checks |
| `execution` | Mandatory gate, query-role pool, read-only transaction, EXPLAIN cost check, timeout and bounded cursor fetch |
| `retry` | Finite attempts using the same context; reviewed correctness/runtime feedback; security violations terminate |
| `audit` | Application-role request lifecycle records; no result rows or raw dependency diagnostics |
| `api` | Question-only request contract, safe errors, body-size limit, health/readiness, schema/search and audit endpoints |
| `evaluation` / `eval` | Frozen truth and identities, safe gold verification, result comparison, sequential collection and deterministic report validation |
| `demo` / `web` / `recordings` | Offline presentation; fixed asset/session allowlists and content hashes; no live execution fallback |

`POST /v1/query` creates an audit-start row before pruning. Catalog validation
checks current metadata and embedding provenance. Generation uses the selected
context once; retries neither retrieve again nor expand to full schema. Every
candidate goes through `SafeQueryExecutor.execute`, which calls the AST gate
before opening an analytical connection. Accepted SQL is planned without execution,
then runs inside READ ONLY / REPEATABLE READ with trusted `pg_catalog` search path
and transaction-local timeout. A server cursor fetches at most row-cap plus one;
the extra row establishes truncation. Results keep positional columns and safe
JSON representations. No public method accepts a pre-approved gate bypass token.

Success stops retry. A security violation stops without model correction feedback.
Only reviewed correctness, cost and timeout failures may produce a bounded
correction request; parser/unsupported/provider/infrastructure failures stop.
Wrong-result SQL that executes successfully is not detectable without gold truth.

Audit finalization persists outcome, validation summaries and provenance. If it
fails, the API returns a safe failure even after read-only execution. Interrupted
requests may retain a `started` row; there is no repair or retention worker.

## Database identities

- `text2sql_local`: trusted local bootstrap owner; fixture, role, catalog and audit
  setup only. The normal app container does not receive this connection URL.
- `text2sql_app`: application health, catalog maintenance/search and audit DML;
  never the identity used for generated analytical queries.
- `text2sql_query`: restricted business SELECT, no audit access, no role inheritance,
  default read-only plus explicit transaction READ ONLY. Identity is checked at
  execution; PostgreSQL ACLs remain independent of the AST gate.

The configured schemas/roles and trusted built-ins must remain stable. Pruning
records a schema fingerprint and runtime checks it before generation/execution;
this is not a transaction-wide defense against a trusted administrator changing
schema mid-request. The local bootstrap owner remains trusted.

## Provider and resource lifecycle

The API default is `LLM_PROVIDER=disabled`: it never silently substitutes fake
answers. Tests inject scripted clients. Ollama uses an explicit installed tag and
loopback-only endpoint, with no redirects, proxies, automatic retry or model pull.
Gemini uses the official locked SDK, fixed HTTPS endpoint and an explicitly chosen
model/key. One cached provider instance serializes cap reservation and transport;
failed requests consume the allowance. SDK retries and function calling are disabled.
The API closes that instance at shutdown; Ollama and executor resources are closed
per request. No model/pool/network connection is constructed at module import.

Readiness checks DB, catalog embedding identity, audit grants and query-role
access. It does not promise that a selected LLM is available or compatible.
Health only checks application-role connectivity. API error envelopes do not echo
credentials, raw driver exceptions or provider bodies.

## Replay and evidence

Replay routes are presentation-only and excluded from the production OpenAPI
contract. IDs are syntax-checked and resolved through a fixed manifest. JavaScript
uses text nodes rather than HTML interpolation, and CSP forbids inline scripts,
framing and unrelated resources. Replay reads no audit history and makes no
provider, embedding, executor or DB calls. Startup still validates configuration.

The three curated sessions are backed by Step 10 source hashes/question/repeat IDs.
Successful displayed rows were recaptured through the safe executor and matched
to live and gold result hashes; the blocked candidate was never executed. They
illustrate behavior and are not evaluation samples. The 900 benchmark observations
and 96 adversarial prompts remain separate aggregate evidence.

## Packaging and CI

The Docker runtime preserves the source-relative `policies/`, `web/` and
`recordings/` layout, installs runtime dependencies from `uv.lock`, and runs as a
non-root user. `.dockerignore` admits only explicit runtime/build inputs. It
contains neither `.env` nor local caches/weights/raw runs. Compose publishes only
loopback ports. Setup is an explicitly invoked disposable container sharing the
local DB network namespace so existing loopback-reset restrictions remain intact.
The normal service has no bootstrap URL and never resets data at startup.

CI uses the same pgvector Compose service and offline fake catalog. It asserts
live-marker exclusion, blocks real HTTP transport, sets model libraries offline,
and runs lint, formatting, strict typing, hooks, coverage and deterministic security
checks. Package installation can use registries; test runtime must not use model
providers. [PACKAGING.md](PACKAGING.md) distinguishes tested local clean-export
acceptance from an actual hosted GitHub Actions run.
