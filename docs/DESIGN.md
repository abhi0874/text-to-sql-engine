# Established design decisions

## Goals and scope

Build a reproducible, free, local-first portfolio project demonstrating LLM
application engineering, data engineering, SQL safety, and measured evaluation.
Step 0 establishes packaging, validated configuration, structured logging, safe
application errors, local PostgreSQL setup, and a health endpoint only.

## Planned architecture

The future flow is schema metadata catalog and drift refresh → embedding retrieval
and foreign-key expansion → column pruning → versioned generation prompts →
deterministic PostgreSQL-dialect sqlglot AST gate → controlled read-only execution
→ bounded execution-guided retry. Audit storage, deterministic evaluation, local
Ollama evaluation, and an offline UI demonstration are planned. These are design
intentions, not implemented guarantees.

Step 0 does **not** implement role separation, a generated business schema,
catalog, pruning, LLM generation, AST gate, safe generated-query execution, retry,
audit, evaluation, or UI. Locking sqlglot, pgvector, and sentence-transformers does
not invoke them or download model weights. There is no hosted model provider.

## psycopg 3 instead of SQLAlchemy Core

Direct psycopg 3 provides explicit PostgreSQL transaction/session control, native
async support, visibility into exact SQL, and minimal abstraction around future
READ ONLY transactions and safety controls. SQLAlchemy Core would provide useful
SQL composition and mapping facilities, but these are not needed for the current
health query. The trade-off is more explicit query organization and result mapping
in application code than with an ORM or SQL toolkit.

The health check opens an async connection per request, executes the fixed SQL
`SELECT 1`, and closes cursor and connection through async context managers.
Connection and statement timeouts bound ordinary connectivity failures. No pool
is needed at this stage. This is not the future dedicated read-only execution
pool, and the current development credentials do not enforce query safety.

## Configuration and resource lifecycle

Pydantic v2/pydantic-settings loads environment variables, with optional local
`.env` convenience. Environment variables override `.env`. DATABASE_URL is
required, must use a libpq-compatible PostgreSQL URL scheme, and must specify a
database. APP_ENV and LOG_LEVEL are constrained values. Credentials are held in
a SecretStr excluded from the settings repr. Validation error rendering hides
input values; callers must not serialize raw validation error inputs to logs.
Only settings required now exist. The FastAPI lifespan validates settings before
serving requests; importing the application is side-effect free.

## Logging and errors

The application logger emits JSON with UTC timestamp, level, logger, and message.
Configuration is idempotent and scoped to the text2sql logger. Exception tracebacks
and arbitrary record extras are omitted. This is not a general-purpose secret
redactor: callers must use safe messages and must never interpolate secrets.
Database failures log a fixed message, and typed application errors expose only a
stable code and public message with an HTTP status. Raw psycopg errors are not
included in the HTTP response.

## Development database

Compose pins pgvector 0.8.0 with PostgreSQL 17, binds its port only to loopback,
uses environment-supplied credentials, and persists data in a named volume.
A pg_isready healthcheck provides startup status; init SQL enables vector for new
volumes. Existing volumes require explicit extension installation if absent.
The image tag fixes the version but is not an immutable digest.

A native PostgreSQL 17 installation with the matching pgvector extension is also
supported: create a local development database/user, enable vector as an
administrator, and supply its URL. Role separation is deferred. Never point tests
at a production database.

## Test strategy

Unit tests validate configuration, structured output, and safe failure behavior.
Only the health failure unit test substitutes a failing connection. Integration
tests use the actual route and psycopg connection, execute PostgreSQL queries, and
verify vector through pg_extension. They are marked for explicit selection but
included by default and never automatically skipped. No SQLite fallback exists.
Coverage is reported for the suite that actually ran, without a final-project
threshold or product-performance claims.

Future fake/recorded providers will make LLM and embedding tests deterministic;
future live LLM tests will require explicit opt-in. No current test loads an ML
model or contacts an LLM service. Local pre-commit hooks use uv-locked tooling.
