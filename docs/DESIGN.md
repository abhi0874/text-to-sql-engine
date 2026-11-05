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
Step 2 now implements the metadata catalog described below.
Step 3 implements retrieval/pruning as described below.
Later steps do **not** yet implement LLM generation, AST gate, safe generated-query execution, retry,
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

The app login has CONNECT and, since Step 2, restricted catalog DML. The query login has CONNECT, USAGE on business,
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

## Step 2 metadata and canonicalization

Frozen Pydantic models represent database identity, tables, ordered columns,
primary keys, and foreign keys. PostgreSQL 17 pg_class/pg_attribute/pg_constraint
queries capture format_type (including precision), nullability, default expressions,
comments, and key arrays expanded WITH ORDINALITY. The allow-list includes only
configured business schemas. Only ordinary base tables (`relkind=r`) are supported;
views and partitioned parents are excluded, as are extension-owned relations.
Catalog/system schemas are explicitly rejected. Metadata access through pg_catalog
does not require SELECT on business rows.

Canonical UTF-8 JSON uses sorted keys with compact separators and SHA-256. Tables
sort by schema/name, columns by ordinal/name, and foreign keys by constraint name.
Composite key column order is preserved because it has relational meaning. The
whole fingerprint includes database identity; no OIDs, timestamps, Python hashes,
or physical row ordering appear in it. Stable object IDs are JSON arrays of
schema/table[/column], avoiding separator collisions for quoted identifiers.
A typed Drift separates added, removed, changed, and unchanged identities.

Table fingerprints depend on all table metadata. Column fingerprints depend only
on the column and its participating PK/FKs. Thus a column comment change refreshes
the column and table, while a table comment change refreshes the table only.
A new/removed column also refreshes its table. Key changes invalidate participating
columns and the owning table. Referencing-table descriptions use target identifiers,
not target descriptions, so target comment changes do not propagate unnecessarily.

## Step 2 descriptions and embedding providers

The LLMClient Protocol exposes only complete(prompt), with a fixture-backed
implementation. Table description fixtures cover all 67 Step 1 tables and were
reviewed against the declared entity names, fields, and relationships; they do not
assert extra business rules. Coverage tests compare fixture keys to real tables.
Current structural details accompany the table prose. Every column gets a tested,
deterministic structural description including types, nullability, defaults,
comments, and PK/FK membership. Unknown table fixtures fail closed; new columns can
be described from their actual metadata. Changing fixtures invalidates the global
description revision (a hash of fixture contents plus rendering version).

Fake embeddings use SHA-256 of dimension index plus UTF-8 text, mapped to finite
float values. They are stable across processes/machines, with no semantic claim.
The real adapter lazily imports sentence-transformers, constructs the configured
model on CPU with trust_remote_code disabled, calls eval, and encodes with
normalization. Local-files-only defaults on. Configuration requires an explicit
model and revision for the real provider. Local model file changes require the
operator to change that revision. The real path is tested with an injected backend,
including NumPy output, without importing the actual model stack or fetching files.
Both paths enforce batch count, dimension, and finite float32-compatible values.

## Step 2 storage and privileges

Bootstrap owns the dedicated catalog schema and its two tables; the application
role receives USAGE and SELECT/INSERT/UPDATE/DELETE only, with no CREATE, TRUNCATE,
ALTER, DROP, or ownership. It also receives USAGE on public so it can use the
already installed vector type/functions; public CREATE remains revoked. The query
role and PUBLIC receive no catalog privileges. Real denial tests cover these
boundaries and preserve every Step 1 mutation test.

Entries store object identity/type, metadata fingerprint, description, provider
provenance, dimension, vector, and refresh timestamp. State stores one committed
whole-schema fingerprint and refresh timestamp. Raw metadata is reconstructed by
introspection, not redundantly copied into storage. Provenance includes fake
algorithm version or sentence-transformers package/model/revision, normalization,
device, dimension, and description revision. Timestamp fields are operational state,
not fingerprint inputs or a request audit log.

pgvector 0.8.0 supports unconstrained vector columns. We use that representation
with a per-row CHECK vector_dims(embedding)=dimension and dimension bounds. Python
also validates batches before writes. This permits model dimension changes without
DDL; provenance changes force all entries to refresh atomically. No vector index
or application similarity-search feature exists yet. A real self-distance and
round-trip test proves storage validity only. Future indexed retrieval will need
to choose dimension-specific indexing and homogeneous provider filters.

## Step 2 refresh and reset transactions

Application refresh uses a REPEATABLE READ transaction and the same advisory
transaction lock as database reset. It introspects, plans changes, describes and
embeds changed/new objects only, upserts entries, removes missing objects, then
updates state. Failures in metadata, fixtures, embeddings, validation, or SQL roll
back the transaction; tests inject a final state-write failure after entry writes.
Concurrent schema modifications outside the controlled setup flow may cause a
transaction error and require an explicit rerun; no automatic retry is implemented.
An unchanged refresh does no description or embedding work, though it records the
successful check time. Provider/description version changes trigger recomputation.

`make db-reset` initializes catalog DDL and clears all catalog state within the
same transaction as the synthetic business rebuild. It never leaves an old catalog
fingerprint attached to newly reset data. Integration tests verify this lifecycle,
real DDL drift, removal, incremental call counts, and rollback. Step 3 adds bounded retrieval/pruning and a focused retrieval benchmark below.
SQL generation and the Step 4 AST gate remain absent.

## Step 3 ranking and catalog compatibility

Application-role PostgreSQL queries use pgvector 0.8.0 `<=>` cosine distance in
ascending order, with identity COLLATE "C" as the secondary order. Similarity is
reported as 1 minus distance. Table queries require kind='table'; column queries
require kind='column' and identities from only final selected tables. A windowed
query bounds candidates per table. Vectors stay in PostgreSQL; only scores and
metadata are returned to Python. There is no ANN index at this scale.

Before ranking, the transaction verifies the current schema fingerprint, exact
catalog object identity/fingerprint/kind coverage, embedding dimension, and provider
and description provenance. Mismatches fail closed and require explicit refresh.
Pruning takes the shared form of the catalog/reset advisory lock in a REPEATABLE READ
transaction. One validated, nonzero question vector is reused for table and column
ranking. Semantic evaluation reuses it for all requested recall k values as well.
No model downloads occur in evaluation: only the real local-files-only provider is
accepted. CPU/eval/normalized inference uses the Step 2 adapter. Stability is tested
on the acceptance machine, not asserted bit-identical across hardware/backends.

Catalog refresh now distinguishes metadata/description changes from provider-only
changes. Provider/dimension changes reuse stored descriptions when metadata and the
fixture/rendering revision match, then regenerate vectors atomically. Description
changes still regenerate both. This avoids unnecessary descriptions during a fake
to real provider transition without mixing catalog and question vector spaces.

## Step 3 bounded FK connection forest

Graph nodes are schema/table identities. Each FK is traversable in either direction,
while its original source, ordered composite columns, referenced columns, and
constraint name remain intact. Only references within the allowed metadata snapshot
are usable. Neighbor identities and full edge identities provide stable tie-breaking.

Start with the highest-ranked semantic table. For each remaining candidate in rank
order, breadth-first search finds the shortest path to the current selected set,
limited to max_join_hops. One visited set per search prevents cycle enumeration.
Accept the path only if final capacity remains, reserving space for all semantic
candidates. This incremental approximation avoids unioning every pairwise path.
It is deterministic, not an optimal Steiner solver. The shortest chosen path can
be rejected by the budget even if a different connection strategy might fit.

If a candidate cannot connect within hop/table bounds, keep it as a new component.
Subsequent searches may attach to that component. Output explicitly records selected
edges/paths, bridge identities, components, and failed semantic connections. No edge
is invented between components. This layer provides no cartesian-join suggestion;
the future AST gate will enforce query safety.

## Step 3 columns and compact context

Keep all PK columns and both sides of every selected FK edge. Add the highest-ranked
nonmandatory columns, with stable score/name ordering. Defaults allow two optional
columns on semantic tables and zero on bridges, with a hard total cap of eight.
Mandatory keys exceeding that cap cause a typed error rather than an invalid
representation. Limits are validated: top-k 1–50, hops 0–8, final tables 1–100,
optional columns 0–20, total columns 1–100; final-table capacity must cover top-k.
The result records scores, reasons, mandatory membership, counts, and budgets.

Both contexts use one serializer: quoted qualified table names, selected columns
with canonical types/nullability, ordered PKs, and selected FK mappings. Tables
and edges sort by stable identity; columns retain ordinal order. Full context uses
all tables/columns/FKs under exactly the same conventions. Descriptions are used
for retrieval but omitted from both contexts to keep this structural representation
compact. Neither contains system instructions, examples, SQL-generation rules, or
retry/safety prompt material.

## Step 3 benchmark and measurement

`synthetic-schema-retrieval-v1` contains 36 manually reviewed questions, six per
domain, spanning single tables, direct/multiple joins, bridges, cross-domain links,
and ambiguous vocabulary. Gold sets were authored from the Step 1 schema before
retrieval was run. They encode required named entities/grouping/relationships;
there is no gold SQL and no claim to cover every alternative valid query plan.
Questions with no column annotations support functional key-retention tests but
no column-recall headline. Gold labels must not change in response to scores.

For each question, recall@k = |gold ∩ first k ranked tables| / |gold|, using distinct
gold table identities. Report the macro mean over all questions at k=3,5,8,10.
Separately report final gold coverage after expansion from the configured top-k
(default 5), mean bridge count, mean final table count, and disconnected-question
count. Expanded coverage is not called recall@k. No question is excluded for poor
retrieval or disconnected output.

The explicit evaluation command loads the named cached Transformers tokenizer.
Counts use encode(add_special_tokens=False, truncation=False) for both full and
pruned text. Removed tokens = full - pruned; reduction percent = 100*(full-pruned)/full.
Reject zero full counts and negative counts; negative reduction is preserved if
pruning ever enlarges a context. Report mean/median/min/max reduction and mean full
and pruned counts, plus all per-question counts. These are tokenizer-specific schema
context measurements, not exact Ollama or future generation-model prompt usage.

JSON reports include benchmark hash/version, committed code revision, schema hash,
provider/model/revision/dimension, package versions, tokenizer identity/revision,
configuration, refresh counts, aggregate scores, and every per-question ranking,
selected tables/columns/context, components, and metric. Clean Git state is required
before evaluation so the recorded revision actually identifies the code. Content-
addressed filenames preserve history. Fake embeddings and injected counts are used
only for deterministic algorithm tests, never claimed as semantic quality.

## Step 3 acceptance observations and limits

The first recorded semantic run is
`eval/results/synthetic-schema-retrieval-v1-834db47b55cf-44b95333a6ce.json`.
It preserves the full 36-question benchmark without filtering or relabeling.
The official Apache-2.0 sentence-transformers model was acquired once into an
ignored repository cache; runtime evaluation used offline/local-only loading.
Its exact model/revision, package versions, tokenizer, and configuration are in
the artifact. No default test acquires or loads this model.

Initial macro recall@5 was 0.7092592593; expanded coverage was 0.8282407407.
Two questions retained disconnected components. Raw per-question failures show
that finance and order vocabulary often retrieves multiple related transaction
or item tables while missing the requested customer, employee, or region entities.
Likely contributors are the compact general-purpose embedding model and similarity
ranking against verbose structural descriptions without task-specific training or
lexical reranking. These are interpretations of the recorded failures, not proven
causal measurements. Shortest FK paths optimize connectivity, not question-specific
join semantics, and cannot infer a missing requested concept reliably.

Token reduction is measured with the embedding model's tokenizer, not an SQL model.
The full context is 6,111 tokens. Transformers warns that this exceeds the model's
512-token input limit; the full context is only tokenized for counting, never fed
through that model, and truncation is disabled. Sentence embedding uses the model's
own sequence-length policy separately. The benchmark has no gold columns, so no
semantic column-recall score is claimed. No latency or SQL accuracy was measured.
Three representative questions were pruned twice with the same cached model on the
acceptance CPU and produced identical results; this is not a cross-hardware claim.
