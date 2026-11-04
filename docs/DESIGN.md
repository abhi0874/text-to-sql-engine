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

Step 1 now implements role separation and a generated business schema.
Step 2+ remains planned and does **not** yet implement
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
pool, and application connectivity now uses a separate CONNECT-only login.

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
administrator, and supply its URL. Role separation is now implemented. Never point tests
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

## Step 1 schema and data

One dedicated `business` schema keeps future allow-lists simple. Its 67 explicit
base-table definitions cover six connected domains. Surrogate integer keys are
stable; employee skills, supplier-product associations, and ticket-tag links use
composite primary keys with a unique surrogate ID. Foreign keys and their indexes
link customers to orders, products to inventory/procurement, employees to commercial
and service activity, and invoices/payments back to orders. Table comments explain
entity and reference context. Numeric money, positive quantities, statuses, and
contract date checks are enforced by PostgreSQL.

The packaged `text2sql.seed` tooling is used rather than top-level scripts so uv
installation, type checking, and source coverage include every loader path. The
static table specification is not a metadata catalog or introspection API.
Generator version 1 uses its own `random.Random(seed)`, fixed dates, stable IDs,
and dependency-ordered parents. Dimension and activity counts differ; child detail
rows have larger counts. Weighted statuses/priorities and varied quantities/prices
support grouping and joins. Invoice lines mirror sold items, invoice totals sum
the lines, and paid/partial/unpaid states determine payment amounts. Other finance
records are simplified synthetic examples, not a complete accounting simulator.
Default scale loads quickly; larger scales are bounded to limit accidental work.
Version changes may change fingerprints; compare independently generated datasets,
not a hardcoded golden fingerprint. Fingerprints sort tables and IDs and use
canonical dates/decimal scales, independent of database physical row ordering.

## Step 1 privileges and reset boundary

Stable non-secret identities are `text2sql_local` (database/bootstrap owner),
`text2sql_app`, `text2sql_query`, and `business`. Passwords and connection ports
come only from settings. Runtime Settings reads the application URL; SetupSettings
requires and validates all three connections without giving runtime a bootstrap
connection dependency. Bootstrap and query URLs are SecretStr values.

The app login has CONNECT only. The query login has CONNECT, USAGE on business,
and SELECT on business tables. Both have no superuser, createdb, createrole,
replication, bypassrls, or inherited memberships. Objects belong to the trusted
bootstrap owner. Database PUBLIC CONNECT/CREATE/TEMP and public-schema privileges
are revoked in this database. Setup-owner default ACLs grant SELECT on future
business tables; a real test inspects effective future-table privileges.
Default read-only sessions are supplemental: users can turn them off, so tests
explicitly do that and demonstrate object ACLs still reject INSERT/UPDATE/DELETE,
TRUNCATE, CREATE, ALTER, DROP, temporary objects, and role escalation.

PostgreSQL defaults allow PUBLIC CONNECT to other databases. Changing ACLs in
those databases would exceed scope, so this project's container mounts ordered
HBA rules allowing the two roles only into `text2sql_local` and rejecting all
other database connections over both TCP and Unix sockets. Native installations
must apply equivalent rules to a dedicated local server. No unrelated server is
changed. These privileges do not prevent expensive SELECTs or replace the future
AST gate, timeouts, cost limits, and controlled execution layer.

Reset requires loopback URLs, the exact project database/bootstrap identities,
matching endpoints, explicit credentials, and a schema ownership marker. An
advisory transaction lock serializes resets. Role changes, schema recreation,
COPY loading, constraints, and row-count checks run in a single transaction;
exceptions roll everything back. CLI failures use a fixed safe message because
raw PostgreSQL errors could echo password-changing statements. Reset is destructive
only for the project's disposable fixture schema; no Docker volumes are removed.
