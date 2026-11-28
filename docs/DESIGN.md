# Established design decisions

## Implemented scope

The repository implements catalog refresh, bounded schema pruning, versioned SQL
prompts, a deterministic PostgreSQL AST gate, read-only execution, bounded retry,
a question-only API/audit trail, frozen/live evaluation, offline replay and an
optional Gemini adapter. [ARCHITECTURE.md](ARCHITECTURE.md) describes the current
system; [EVALUATION.md](EVALUATION.md) records measured results, including pruning
and retry regressions. Docker/CI and clean-export evidence are documented in
[PACKAGING.md](PACKAGING.md) and [STEP13_ACCEPTANCE.md](STEP13_ACCEPTANCE.md).

The sections below retain implementation rationale from successive project steps.
Where a section describes what its step introduced, that is a historical boundary,
not a claim that later approved modules remain absent. There is no hosted public
deployment, authentication or live Gemini evaluation.

## psycopg 3 instead of SQLAlchemy Core

Direct psycopg 3 provides explicit PostgreSQL transaction/session control, native
async support, visibility into exact SQL, and minimal abstraction around
READ ONLY transactions and safety controls. SQLAlchemy Core would provide useful
SQL composition and mapping facilities, but these are not needed for the current
health query. The trade-off is more explicit query organization and result mapping
in application code than with an ORM or SQL toolkit.

The health check opens an async connection per request, executes the fixed SQL
`SELECT 1`, and closes cursor and connection through async context managers.
Connection and statement timeouts bound ordinary connectivity failures. No pool
is needed at this stage. The analytical executor has a separate query-role pool. Application connectivity
uses its own role, with limited catalog/audit privileges.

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
Coverage is reported for the suite that actually ran, with a final 85% minimum.
Test coverage is not a model-performance metric.

Fake/recorded providers make default LLM and embedding tests deterministic;
live provider tests require explicit opt-in. No current test loads an ML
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
changed. These privileges do not prevent expensive SELECTs or replace the
Step 4 AST gate and the Step 5 timeouts, cost limits, and controlled execution layer.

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
SQL generation remains absent; Step 4 now adds the AST gate.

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
the Step 4 AST gate applies independent structural safety checks.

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

## Step 4 AST gate and parser contract

The dependency is pinned to **sqlglot 30.29.0** in both packaging and the lockfile.
The gate checks that version at runtime; upgrading requires new AST/scope tests.
Installed parser source and the official sqlglot AST/scope reference were inspected.
`tests/gate/test_sqlglot_contract.py` captures material assumptions: SELECT is
`Select`; WITH is its `with_` argument; set roots are `Union`/`Intersect`/`Except`;
SELECT INTO is an `Into`; row locks are `Lock`; LIMIT ALL uses `Var`; FETCH uses
`Fetch`/`LimitOptions`; a qualified function is `Dot` with an `Anonymous` call.
A critical observation: `traverse_scope` does **not** visit mutating CTE bodies as
query scopes. Full AST inspection is required independently of scope resolution.
`Scope.selected_sources`, `outer_columns`, and `columns` were verified against the
installed release. The gate uses its own small explicit namespace resolver instead
of inheriting optimizer alias expansion or partial qualification behavior.

The PostgreSQL dialect subclass changes only two parser behaviors. It suppresses
`_warn_unsupported`, whose upstream fallback warning includes candidate SQL.
Unsupported command ASTs still reject. It also preserves quoted function names
as `Anonymous` and quoted bare names as identifiers. Upstream otherwise recognizes
some quoted built-in names case-insensitively (`"ABS"` becomes `Abs`), unlike
PostgreSQL. Both overrides use signatures verified in the installed source.
Quoted function and column regression tests protect these assumptions.

Parsing uses the parser's statement list, never string splitting or SQL regexes.
Empty entries and comment-only `Semicolon` nodes do not count as actual statements.
There must be exactly one actual statement. Comments and parser metadata are
removed before decisions; unquoted ASCII identifiers fold to lowercase, quoted
identifiers preserve case. This deliberately avoids optimizer normalization that
honors `sqlglot.meta case_sensitive` comments. Identifiers over 63 UTF-8 bytes,
NUL-containing identifiers, and unquoted non-ASCII identifiers reject rather than
risk differing server normalization/truncation. Input is bounded to 32,768 Python
characters and 4,096 AST nodes. These are parsing budgets, not execution limits.

Only SELECT/set-operation roots pass. Every AST node must be in the reviewed
surface; DDL/DML/commands, SELECT INTO, locks, and recursive WITH reject anywhere,
including unused CTE bodies. FROM sources must be catalog base tables, preceding
CTEs, or aliased derived SELECT/set queries. Unexpected source modifiers reject.
Unknown constructs fail closed. The gate is not a complete PostgreSQL compiler:
it proves supported names/scopes and structural rules, not all data types,
aggregate grouping validity, expression runtime errors, or function arities.

## Step 4 namespaces and provenance

The caller supplies an immutable Step 2 `Snapshot` obtained separately through
metadata introspection. There are no identifier-by-identifier database queries,
embeddings, generation, network calls, or query-role connections. Snapshot/DDL
freshness is a caller responsibility; the Step 5 section documents the remaining
validation/execution schema-drift assumption. Trusted catalog metadata, default PostgreSQL built-ins/operators, and
unmodified role boundaries are part of the current trust model.

Base tables resolve by exact schema/name against allowed snapshot entries. An
unqualified name must have exactly one allowed match, then the AST receives its
explicit schema. `pg_catalog`, `information_schema`, and `catalog` cannot be enabled
by policy; `public` is not in the default allow-list. No search_path inference is
used. Aliases hide base names. Qualified columns and wildcard qualifiers must name
a visible relation, and optional schema qualifiers must match an unaliased base
relation. Each output column carries its originating base columns for the result's
reference inventory; no values are read.

CTEs are resolved left-to-right, with lexical shadowing and no forward/recursive
lookup. Nested WITH scopes copy their inherited CTE mapping. Explicit CTE/source
column lists rename outputs positionally, including a shorter prefix; excess or
duplicate list names reject. Duplicate CTE/source aliases reject. Physical tables
inside CTEs always undergo the same schema and column checks. Derived and CTE
expression outputs require explicit aliases or a column-name list because the
gate does not guess PostgreSQL's inferred expression labels. Bare projected
columns keep their names. Duplicate output names remain duplicate; a later
ambiguous reference rejects rather than picking one.

Scalar/EXISTS/IN subqueries can resolve references outward through enclosing
SELECT namespaces. A locally shadowing alias cannot fall back outward when its
column is missing. Derived tables cannot correlate without LATERAL, which is
unsupported. CTE bodies conservatively cannot correlate to an enclosing SELECT.
Scalar/IN subqueries require one output; EXISTS may have multiple outputs.

ORDER BY permits bare output names with PostgreSQL's output-name priority;
GROUP BY prioritizes input columns, then bare output names. Ordinals are checked
against projection width. Output aliases are unavailable in WHERE/HAVING and
within ORDER BY expressions. Set-operation ORDER BY resolves only result names or
ordinals. Inline windows validate partition, order, and function argument columns;
named windows are deliberately unsupported.

Projection `*` and `alias.*` are permitted only over fully validated sources.
Expansion is maintained in the resolver's schema, without rewriting SELECT lists.
COUNT(*) is special syntax, not a column. Qualified stars cannot reference an
unknown alias. USING checks a unique existing name on each side and creates a
merged unqualified output, retaining both qualified inputs. Chained USING is
supported; ambiguous inputs and duplicate USING names reject. Outer joins retain
PostgreSQL's own output/null/coalesce behavior because the gate does not rewrite
join or projection expressions.

## Step 4 functions, joins, and budgets

Function security combines reviewed exact sqlglot built-in node classes and a
small reviewed `Anonymous` name set with the YAML blocklist. Every Func node is
visited, including functions in nested predicates, windows, unused CTEs, and row
bounds. Unknown functions reject. Only reviewed functions may be explicitly
qualified, and only with `pg_catalog`; an allowed table schema grants no function
permission. Quoted mixed-case function names reject rather than being folded.
Blocking conservatively folds function identity, including quoted dangerous case
variants. Exact names or a single trailing `*` use equality/prefix checks, never
policy regex evaluation. Canonical parser synonyms and PostgreSQL spellings such
as `TimestampTrunc` → `date_trunc` are checked together, so policy tightening is
not lost during parser normalization.

Default blocked families cover sleep, server-file/directory access, dblink and
large objects, backend cancellation/termination, advisory locks, sequence mutation,
configuration/reload operations, WAL/backup/replication management, and dynamic
query-to-XML entry points. The reviewed built-in set is an additional restriction,
not a claim that a blocklist can enumerate every dangerous extension. Safe
unqualified built-ins retain normal PostgreSQL rendering; the Step 5 executor
pins a trusted search_path and relies on maintained restrictions on creating functions,
operators, casts, and relations. This step never resolves server overloads.

Every Join node counts once across the entire tree, including unused CTEs and
subqueries; repeated references to a CTE do not multiply its body count. Maximum
joins is 8. NATURAL, CROSS, comma/unconstrained, and one-sided predicates reject.
An ON condition needs a direct column equality connecting the new relation to the
already-visible relation set. AND needs at least one such conjunct; every OR
branch needs one. Both keys must have base-column provenance, rejecting joins on
constant-only derived outputs. USING provides the equivalent connection after
name validation. Inequality-only and expression-only join keys are conservative
false rejections. This is a structural rule, not theorem proving or a selectivity
estimate; data-dependent tautologies and expensive many-to-many joins are not
fully detectable here.

Query depth is the maximum number of SELECT/set-operation nodes on any AST path.
The root counts as one; nested SELECTs in CTEs, derived/scalar queries, EXISTS/IN,
and set branches add one each. Wrapper Subquery/With nodes and scalar arithmetic
do not add depth. Maximum depth is 8. Traversal is iterative for measuring global
budgets; the resolver only recurses after depth validation.

## Step 4 limits, failures, and policy

Only the root result limit is injected/capped. Missing LIMIT or LIMIT ALL becomes
100. Integer literals from 0 through 100 are preserved; larger integers cap at
100. FETCH FIRST/NEXT n ROWS ONLY is converted to LIMIT; omitted FETCH count means
one. WITH TIES/percent/dynamic/null/string/fractional/negative bounds reject.
OFFSET is preserved only as a nonnegative integer literal. Bounds above PostgreSQL
bigint range reject. Nested limits are validated under the same literal rule but
not capped, so their query semantics remain intact. An AST-generated PostgreSQL
string is reparsed, shape/function/scope checked again, and must have identical
budgets, base references, effective limit, and serialized SQL after validation.
Any discrepancy rejects. There is no string-concatenated SQL rewrite.

`ValidationResult` exposes acceptance, original and canonical SQL, accepted-only
safe SQL, stable typed violations, statement type, base references, join/depth
counts, and effective limit. The gate reports the first failing rule deterministically.
`models.Code` defines the public taxonomy. Security includes multi-statement,
non-query/mutation/INTO/locking, unapproved functions/schemas, and cartesian joins.
Correctness includes parse/name/ambiguity/scope/row-bound errors and excessive
join/depth budgets. Unsupported constructs have their own category; policy and
unexpected validator errors are internal failures. Retry classification exists
as data only; no retry behavior is implemented. Failures expose fixed messages,
never exception strings or candidate SQL in logs. Original SQL is returned to its
caller intentionally and must not be treated as safe log content.

`policies/gate.yaml` is explicitly loaded; there is no permissive default on load
failure. Frozen strict Pydantic models reject unknown/missing fields, coerced
numeric strings/booleans, empty/duplicate lists, reserved schemas, non-normalized
patterns, and invalid bounds. YAML aliases, merges, duplicate keys, nested
configuration structures, and oversized files reject. The committed JSON schema
is generated from the runtime model and checked for equality in tests; reserved
schema rules and other cross-field semantics additionally run in Python. Runtime
revalidation also prevents a corrupted/model-copied policy from relaxing bounds.

## Step 4 supported surface and limitations

The focused corpus has 48 fixed analytical SQL examples, independently run as
original and rewritten SQL against the real 67-table database with the query role.
It covers aliases, CTE lists/shadowing, aggregates, correlated references,
JOIN/USING, set operations, windows, CASE, filtering, quoted identifiers, and row
bounds. Rejection cases are never executed. Separate tests prove no connections
or I/O occur with preloaded policy and snapshot, inject parser/resolver/rewrite
failures, and check version/AST contracts. Six Hypothesis property families use
500 examples each in `gate-acceptance`; the 500 ms per-example deadline and all
health checks remain enabled. The ordinary profile uses 50 examples each. The
larger deadline accommodates instrumented Python runs; no timing claim follows.

Unsupported safe features are documented in LIMITATIONS.md. In addition, parenthesized
root queries/set operands, unnamed derived sources, user-defined/complex casts,
whole-row references, and dialect extensions can reject. This supported surface
is intentionally narrower than PostgreSQL. The later Step 10 evaluation measures accuracy, tested-case safety and latency;
its exact scope is in EVALUATION.md. Database permission
checks remain unchanged and necessary if parsing, catalog assumptions, or future
execution integration fails. The Step 5 section below now implements the transaction/read-only execution
boundary, statement timeout, execution row cap, and EXPLAIN cost checks.

## Step 5 safe execution facade and verified APIs

Verified installed versions: psycopg **3.3.8**, psycopg_pool **3.3.3**, PostgreSQL
**17.6**, sqlglot **30.29.0**. Installed signatures/source were inspected for
`ConnectionPool(open=False)`, `open(wait=True, timeout=...)`, `connection()`,
`close()`, reset callbacks, `Connection.transaction()`, and named
`ServerCursor.fetchmany(size)`. Official psycopg documentation was cross-checked.
The existing Step 4 `ValidationResult` and parser contract remain unchanged.

`SafeQueryExecutor.execute(sql)` always calls Step 4 validation before any checkout.
An accepted result must have no violations, nonempty safe SQL, and an integer
LIMIT between 0 and 100. Otherwise execution fails closed. Only this safe SQL is
passed to EXPLAIN and the named cursor. Gate rejection preserves its violation
categories. The public package exports the facade, settings, and result; no raw
execution helper is exported. Python-private pool access in integration tests is
solely for independent database defense proofs, not a supported application API.

The synchronous executor owns its pool, with explicit open/close and context-manager
lifecycle. Pool construction does not open connections. `ExecutionSettings` is a
separate environment settings model with no application/admin credential field.
It requires explicit host/database/password and the fixed query login. Service,
options, and other DSN overrides are rejected. Server-side configure checks BOTH
`current_user` and `session_user`; string validation alone is insufficient.
Settings are revalidated at facade construction even if a caller used model_copy.
Defaults: minimum 1 / maximum 2 connections; allowed sizes 1–4; acquisition/startup
wait 3 seconds (positive, at most 30); queue bound 8; one background worker. libpq
connect timeout is the acquisition timeout rounded up to whole seconds. Pool
startup fails with a sanitized `pool_unavailable` exception and closes the pool.
Execution on unopened/closed/exhausted pools returns a sanitized typed outcome.

## Step 5 transaction and timeout sequence

The production order is:

1. Step 4 validation and accepted-result invariant checks.
2. Acquire a query-role connection.
3. `conn.transaction()` then `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY`.
4. `SET LOCAL search_path = pg_catalog` and parameterized
   `SELECT set_config('statement_timeout', milliseconds, true)`.
5. `EXPLAIN (FORMAT JSON)` on gate-produced safe SQL, followed by cost comparison.
6. Execute safe SQL using a uniquely named server-side cursor and bounded fetch.
7. Close cursor, finish transaction, return checkout, then return success.

Connections use autocommit outside the explicit transaction, preventing an implicit
transaction/savepoint from undermining SET TRANSACTION. Read-only mode is explicit
for every request, independent of role defaults. Integration tests disable the
session's default read-only setting before the actual facade transaction and still
observe `on` inside execution. Base tables are already schema-qualified by Step 4;
search_path allows only trusted pg_catalog built-ins. The query role cannot create
temporary tables or functions. EXPLAIN and fetching share the same transaction.

The default timeout is **3000 ms**, validated in [1, 30000]. This gives ordinary
seeded analytics headroom without allowing unbounded statements. The third
set_config parameter is true, so timeout changes are transaction-local and roll
back automatically. PostgreSQL enforces timeout on each EXPLAIN/DECLARE/FETCH
statement, not a global request deadline. There is one bounded analytical fetch.
Real integration tests use test-only `pg_sleep(0.2)` with a 10 ms timeout to prove
server cancellation and reuse; pg_sleep remains blocked by the production gate.

Transaction contexts unwind on failure, including Python interruption; interrupted
calls do not return success. PostgreSQL QueryCanceled maps to `query_timeout`
with a neutral cancellation message (the server may also have cancelled it for
other reasons). Python KeyboardInterrupt propagates after cleanup. Cost rejection,
EXPLAIN/SQL errors, serialization failures, and other internal exceptions roll back
and return no rows. The pool's verified core resets INTRANS/INERROR or discards
broken connections. Its reset callback runs `DISCARD ALL` in idle/autocommit mode
to remove session changes, portals, and prepared state. Automatic prepared
statements are disabled (`prepare_threshold=None`), avoiding a client/server cache
mismatch after DISCARD ALL. Tests prove reuse of the same backend PID, idle state,
restored timeout, and successful subsequent facade execution after failure.

## Step 5 planner estimate calibration

The existing loader already runs ANALYZE after seeding; no setup privilege or
statistics change was needed. Before choosing the threshold, non-executing JSON
plans for all 48 Step 4 corpus queries were obtained under the query role in a
read-only transaction. [Recorded costs](evidence/step5-cost-calibration.json)
are indexed by the fixed corpus order. On PostgreSQL 17.6 with seed 42 / scale 1,
root Total Cost ranged from **0.01 to 253.92**; the correlated scalar aggregate
(case 23) had the maximum. The committed default **500 planner units** gives
roughly twice this observed upper value. It is a local-demo heuristic, not a
universal safe cost or latency estimate. A fresh corpus integration run verifies
all 48 pass with this default. Data/statistics changes can legitimately cause
rejection and require review rather than automatic threshold escalation.

`total_cost` accepts exactly a one-item decoded JSON list, a root containing Plan,
a plan object with Node Type, and a finite nonnegative numeric Total Cost. Missing,
extra root metadata, boolean/string/null/nonfinite costs, malformed shapes and
EXPLAIN errors fail closed. It does not try to sum child costs. Equality with the
threshold passes; a larger cost rejects with both observed cost and threshold in
the result. Configuration requires a finite positive cost threshold, at most
100000. Tests set 0.01 against an observed 2.67 query, spy on server cursor execution
to prove zero execution calls, and then reuse the same connection successfully.
The statement is always `EXPLAIN (FORMAT JSON)`, never its ANALYZE variant.

## Step 5 bounded results and typed errors

The runtime row cap defaults to 100 and is independently validated in [1, 100].
A named server cursor performs one `fetchmany(row_cap + 1)`; a client-side cursor
would already buffer the query result and would not provide this transfer bound.
Only at most cap rows are normalized/returned. The extra row indicates truncation;
it does not describe rows hidden by the gate's SQL LIMIT. Integration proof uses
runtime cap 10 with gate LIMIT 100 and returns 10 rows with truncated=true. Zero
and smaller SQL limits also pass. There is no unbounded analytical fetchall.

Values are JSON-safe primitives or recursively normalized arrays/objects. Decimal
values retain exact text; date/time values use ISO format; UUIDs are strings and
bytes are base64. Unsupported/nonfinite values cause rollback and an internal
failure with no partial rows. Rows are positional tuples and column names remain
separate, preserving duplicate names. Row count is bounded, but a single value,
array aggregation, plan, or server-side intermediate may still be large. There is
no byte-budget, total-request deadline, or production-capacity guarantee here.

Typed error codes are gate_rejected, invalid_gate_result, explain_failed,
cost_limit_exceeded, query_timeout, database_execution_error, pool_unavailable,
and internal_execution_error. The original gate's security classifications remain
available; there are no retry hints/classification logic. Public messages never
use str(driver_exception). Execution logging records only fixed error codes. A
filter on psycopg.pool replaces background lifecycle log messages and exception
fields with a fixed message, because upstream messages interpolate exceptions.
This deliberately sanitizes that logger globally once an execution pool is
constructed. No candidate SQL/DSN/traceback is logged by the execution layer.

The schema snapshot remains a trusted caller input acquired separately. Repeatable
read and trusted search_path protect execution context but do not atomically bind
an earlier application metadata snapshot to later DDL. Administrative schema drift,
server definitions, overload resolution, planner misestimation, and resource use
remain trust assumptions/limitations. The existing database ACLs remain unchanged.
Step 6 generation, Step 7 retry and Step 8 API/audit are described below.

## Step 6 shared completion and generation

The sole LLMClient Protocol lives in llm/client.py, independent of catalog and SQL
logic. Request contains immutable typed messages, temperature and optional seed;
Response contains text and provider, configured model identifier and actual sent
parameters. FakeClient is ordered, deterministic and network-free with explicit
history/exhaustion. Catalog FixtureClient implements the shared protocol while
retaining a concrete string-call overload for backward compatibility; there is no
second protocol and the reviewed descriptions/revision fingerprints are unchanged.

Ollama uses HTTPX (already locked, now runtime dependency) directly. The official
https://docs.ollama.com/api/openai-compatibility reference was inspected: chat
completions supports temperature and seed. Defaults 0/42 are recorded, not promises
of bitwise model determinism. HTTPX client construction sets explicit timeout,
trust_env=False and follow_redirects=False; default transport retries are zero.
URLs must be HTTP with explicit port and /v1 path on 127.0.0.1, localhost, or ::1,
without credentials/query/fragment. Model is read from OLLAMA_MODEL at construction;
no default tag, list selection or pull occurs. Use an actual locally installed
model: the local Ollama service and its routing configuration remain trusted.
Only one nonempty assistant choice with finish_reason=stop and no tool calls is
accepted. Errors expose stable codes without response body or exception contents.
Clients must be closed explicitly. There are no network calls during import.

Generation accepts the existing typed PrunedSchema; no catalog lookup, embedding,
pruning, or execution imports exist in the generator. Version sql-generation-v1
pins instructions and examples-v1. Future semantic edits require a version bump.
Canonical request JSON uses sorted keys, compact separators, ensure_ascii=False
and UTF-8, hashed with SHA-256. This includes messages and generation parameters;
it is provenance, not a signature. Six fixed examples cover filter, aggregate,
join, grouping, CTE, and window shapes. They are not an evaluation dataset.

Static system content and JSON-encoded question/context in the user message keep
untrusted text out of instruction construction. Few-shot objects are usable only
when present in supplied context. This cannot guarantee injection resistance or
correct schema use. Extraction accepts trimmed raw SQL or exactly one complete
SQL/generic fence. Parser use checks one syntactic statement, not read-only or
catalog safety; even a DELETE remains an untrusted candidate. Ambiguous/prose
responses fail with raw response retained on the typed GenerationError for explicit
diagnostics, never automatically logged. Provider errors become typed generation
failures. One generate call makes one completion call; Step 7 coordinates retries separately.

Tests/live is marked live_llm and pytest defaults exclude that marker. Explicit
make live-llm-smoke overrides marker selection and runs sequentially. Missing tag
or unavailable server is an optional-live skip, not a required-test skip. All
ordinary transport tests use HTTPX MockTransport; fake-path tests prohibit socket
and real-provider construction. Health/execution remain independent of generation.
Step 3 metrics/gold labels are untouched. No SQL accuracy or model success metric
is claimed. Steps 9–10 evaluation is documented below and in EVALUATION.md.

## Step 7 execution-guided coordination

The synchronous ExecutionGuidedRunner injects the LLMClient, public SafeQueryExecutor,
RetryConfig and initial Step 6 generation callable. It owns no pool, provider,
catalog lookup or embedding/pruning operation. Run accepts GenerationRequest, so
the caller supplies the fixed typed Step 3 schema. Initial generation remains the
unchanged Step 6 function; correction uses the same completion contract and Step 6
candidate extractor. Neither provider nor executor contains orchestration logic.

The finite range is max_retries + 1. Default 2 means indices 0, 1, 2; the final
retry_count/retries_used is total_attempts - 1. Strict integer validation rejects
booleans, strings, negative values and values above 5, and the runner revalidates
injected configuration. Every produced candidate invokes executor.execute, which
always invokes the complete gate before any checkout, EXPLAIN or execution.
Success terminates immediately. Failed generation attempts count in history but
have no fabricated execution outcome. No second model call follows provider or
output-format failure. Unexpected dependency exceptions become fixed typed errors.

### Reviewed policy

| Source | Category | Feedback/retry |
| --- | --- | --- |
| Any SECURITY gate classification | security | Immediate stop; no correction |
| table_not_found, column_not_found | correctable | Use only supplied tables/columns |
| ambiguous_column, invalid_alias_or_scope | correctable | Qualify references/use valid scope |
| too_many_joins, query_too_deep, invalid_limit | correctable | Simplify structure/use supported row bound |
| cost_limit_exceeded, query_timeout | correctable | Generic simplification only |
| pool_unavailable, database_execution_error | infrastructure | Stop; no SQL rewrite |
| parse/unsupported/internal gate errors, invalid gate result, EXPLAIN/internal execution failures | internal | Stop conservatively |

The actual Step 4 taxonomy supplies security classification. A security member in
mixed violations overrides correctness; disagreement with the canonical taxonomy
cannot downgrade security. Only explicitly reviewed correctness codes allow retry.
Parser/unsupported failures are deliberately terminal, even where the gate calls a
parse issue correctness. The database error has insufficient public structured
detail to distinguish repairable SQL from infrastructure, so it is never retried.

Feedback is a fixed mapping, never interpolated from violation messages, locations,
plans, cost thresholds, SQLSTATE diagnostics or driver exceptions. Failed execution
history is reconstructed from stable codes and canonical gate messages; arbitrary
dependency diagnostic strings are discarded. Actual cost/plan data is omitted from
correction feedback and failure history. The final underlying failure remains in
history and final_failure; retry_exhausted is a distinct terminal status.

### Correction and provenance

Version sql-correction-v1 uses a static system contract plus reviewed feedback.
Original question, exact PrunedSchema.context and previous candidate occupy JSON
fields in a user message. They cannot change the static instruction construction,
but remain untrusted model inputs. Full_context is never substituted. No table is
retrieved after a failure, so a missing relevant table may prevent recovery.

Canonical complete Request JSON (sorted keys, compact separators, ensure_ascii=False,
UTF-8) is SHA-256 hashed, matching Step 6. Parameters are temperature 0/seed 42.
Every completed generation stores provider, exact model identifier, parameters,
candidate, raw response, prompt version and hash. Semantic changes require a new
correction prompt version. Raw model output/question/SQL can contain user-sensitive
data and must not be blindly logged; diagnostic sanitization is not general text DLP.

An attempt's correction field describes its outgoing correction request, created
only when policy allows retry AND budget remains. Security failure has no such
prompt or hash. A security failure on a later attempt can retain incoming generation
provenance from the preceding correctness correction; it creates no further prompt.
retry_allowed is policy eligibility, not a promise of remaining budget. At exhaustion
it can be true with correction=null. The final attempt has no outgoing correction.

Immutable Attempt/RunResult validators reject contradictory success/failure state,
invalid numbering, continuation without correction, terminal corrections, budget
overflow and mismatched terminal status. Final convenience properties derive from
history to prevent stale counts or duplicated final results. No audit persistence,
request IDs or query endpoint is added inside retry. Step 8 owns API/audit.
Step 10 measured retry uplift of −0.33 pp and zero successful corrections; see
EVALUATION.md for the frozen measurement and its limits.

### Verification boundaries

Fake-provider scenarios prove exact model/facade counts 1/1, 2/2 and 3/3, early
security stop and exhaustion. Real PostgreSQL tests spy on the public facade and
gate for each candidate, forbid checkout for rejected sequences, and observe only
accepted SQL at server cursors. The cost retry uses a test-only 0.05 threshold and
SELECT 1 correction; production remains 500. The timeout retry injects QueryCanceled
once through the real executor before a real successful query. This verifies typed
timeout orchestration, not a new wall-clock timeout measurement; Step 5's existing
real cancellation/rollback tests remain unchanged. Default tests use no live LLM.

## Step 8 HTTP composition and lifecycle

The module-level app remains create_app(). Lifespan validates Settings and creates
a Runtime; it makes no database/model call. Synchronous query/schema/audit/readiness
routes run in FastAPI's thread pool; health retains its existing async driver path.
Factory injection allows tests to supply fresh scripted LLMs and fake embedders.
The Runtime is stateless between queries. Each metadata/audit connection is scoped
to a context manager, each query gets an independently owned safe executor/pool,
and each real query closes its Ollama HTTP client in finally. Lifespan discards the
composition root on shutdown. Pools are deliberately request-owned rather than
eagerly opened: health still works with missing catalog/query-provider dependencies,
and readiness can return a typed failure rather than preventing startup entirely.

ApiSettings restricts introspection to business and embedding_local_files_only=true;
injected settings are revalidated. LLM_PROVIDER is disabled by default or explicitly
ollama. There is no default fabricated answer, network provider fallback or import
side effect. Schema/readiness construct at most the lazy embedding wrapper and
validate catalog provenance without calling embed or loading weights. Search uses
the existing table_ranking and validate_catalog functions. Query pruning calls the
existing prune_connection exactly once. Catalog refresh remains administrative.

The public POST body has only question, a strict trimmed nonblank string <=4000
characters; extra fields are forbidden. BodyLimit is pure ASGI middleware that
buffers at most 16384 actual bytes before downstream JSON parsing. A declared
oversize rejects early, but actual accumulated size is always checked. It handles
multiple chunks, missing/dishonest lengths and disconnects, then replays the bounded
body once. Oversize never reaches audit or orchestration. The limit includes JSON
encoding overhead, so a Unicode question may hit the byte limit before 4000 chars.

### Mandatory audit lifecycle

The server generates UUID4 and commits audit-start before any pruning, model
construction or analytical SQL. The Runtime prunes, then checks the execution
snapshot fingerprint still matches the selected context. Step 7 receives that exact
typed context; all SQL uses its existing safe facade. Schema drift stops safely.
The service maps the RunResult and commits finalization before returning rows.

audit.requests is bootstrap-owned in a separate schema. Columns are request_id UUID
primary key, created_at/completed_at timestamptz, question, constrained outcome,
duration_ms and details JSONB. JSONB validates against AuditDetails: retrieved tables,
candidate/safe SQL, final validation code/category summary, retries, attempt
summaries, prompt/model/provider/parameter provenance, row count/truncation, scalar
estimated cost and safe final error code. Attempt summaries exclude raw Response.text,
GenerationResult.raw_response and full prompt text. Actual result rows are not stored.
Validation accepted=null means no trustworthy gate outcome was available.

Start and finish each use a separate committed application-role transaction, so a
later failure does not roll back the initial record. Finish only updates a matching
started row; missing/already-finalized rows fail. App connections verify current_user
and session_user are text2sql_app. Parameter placeholders handle every supplied
question, candidate payload, UUID, outcome, cursor and limit. Table/order identifiers
are fixed. Audit schema USAGE plus table SELECT/INSERT/UPDATE are granted to app;
PUBLIC and query role privileges are revoked. No ownership, DELETE or DDL grant is
added to app. The existing query role permissions and Step 5 execution path remain.

Initial persistence failure returns audit_unavailable/503 with the server UUID and
zero pruning/model/executor calls. Finalization failure also returns 503 even when
read-only SQL already succeeded; its initial row remains started with completed_at
null. Process interruption can produce the same incomplete record. No repair job,
retention policy or recovery retry is added. Duration uses perf_counter from before
audit-start until immediately before final update, excluding that update and response
transmission. It is per-request diagnostic timing, not performance evaluation.

### HTTP contracts

QueryResponse includes request_id/outcome, selected tables, candidate/safe SQL,
columns/rows, count/truncation, retries, validation, scalar cost and safe attempt
metadata. Failure PublicError contains a fixed code/message and request_id if query
orchestration began; X-Request-ID matches it. Client request IDs are ignored.
Central handlers replace validation details (including input echo), raw unexpected
exceptions and dependency diagnostics with fixed responses. Health's established
AppError shape is preserved. No question, SQL, credentials or exception text is
added to application logs; audit persistence failures log a fixed event only.

| Failure | HTTP |
| --- | --- |
| Invalid body/parameters, generated security rejection, exhausted correction, malformed model output, unsupported query | 422 |
| Actual or declared oversized body | 413 |
| Pruning/provider/audit/execution infrastructure unavailable | 503 |
| Unexpected internal orchestration/serialization error | 500 |

GET /v1/schema exposes sorted business Table metadata and reviewed descriptions.
GET /v1/schema/search validates q (1–4000, nonblank) and top_k (1–20), returning
existing ranking scores and descriptions. Neither generates SQL. GET /v1/audit
defaults to 25 records, maximum 100, optional Outcome filter and before UUID cursor.
Ordering is created_at DESC, request_id DESC; the cursor resolves the corresponding
tuple in a parameterized subquery. Missing/deleted cursors return an empty page.
An exactly full final page may supply a cursor whose next page is empty. No offset,
dynamic ORDER BY or unbounded fetch is exposed.

GET /ready verifies app identity/connectivity, current catalog fingerprint and
embedding provenance, audit SELECT/INSERT/UPDATE access, and acquisition/identity
of a real query-role connection through a new readiness-only executor method.
It never invokes generation or analytical SQL, and does not promise model availability
or loaded embedding weights. Dependency failure returns 503/dependency_unavailable.
GET /health retains its existing real database probe. Generated OpenAPI includes
all six endpoints with typed models; it is not a hand-written specification.

### Setup and evidence limits

make db-reset uses the existing marked local bootstrap boundary and additionally
initializes/clears audit in the same transaction. Business data/fingerprint is
unchanged; catalog reset remains empty until explicit make catalog-refresh.
make audit-init is idempotent and retains rows. API startup performs neither action.
No dependency update was required; uv.lock remains current.

HTTP integration tests use TestClient with real PostgreSQL and deterministic fake
providers, instrument actual facade/server-cursor calls and verify query-role identity.
They prove matching audit records for success/retry/security/exhaustion/provider and
pruning failures, incomplete finalization, role denials, keyset pagination and
independent concurrent request histories. Fake vectors and scripted SQL are behavioral
fixtures, not semantic accuracy evidence. The audit stores questions/SQL intentionally:
this unauthenticated local service requires external access controls before public
deployment. These API tests establish behavior; the separate Step 10 evaluation
reports benchmark accuracy, latency percentiles and retry uplift.

## Step 9 evaluation boundary

The fixed custom benchmark, result canonicalization, review manifest, three primary
ablations and provenance contract are documented in [BENCHMARK.md](BENCHMARK.md).
Runtime code is in `text2sql.evaluation`; `eval/harness` supplies offline-provider
commands. Candidate SQL goes through the existing generation/retry/gate/execution
path. The only execution change is additive PostgreSQL type OIDs for exact typed
comparison; public API response shapes and security controls are unchanged.
Gold truth is frozen separately from candidate output and checked against actual
seeded data. Pruning failures never invoke full-schema fallback. Fake smoke output
is harness validation only, not model-quality evidence. Step 10 results are in EVALUATION.md.
## Step 11 recorded presentation

The existing FastAPI app serves `/demo`, two fixed assets and read-only
`/v1/demo/sessions` routes. The replay module has no provider, executor, database
or embedding dependencies. Startup validates configuration; the existing lazy
runtime opens no database/model for replay. Production routes remain unchanged.

`recordings/index.json` contains trusted IDs and per-session canonical SHA-256
hashes; the bundle hash covers the ordered index. Canonical JSON uses sorted keys,
compact separators and UTF-8. Typed models reject unknown fields, invalid IDs,
versions, types, inconsistent rows and unsafe blocked-session states. Requests
look up IDs in a validated dictionary rather than constructing file paths.
Hashes identify content; they are not signatures against malicious maintainers.

The recording builder derives real candidates from validated Step 10 files.
Successful rows are recaptured through the safe executor and verified against
original result hashes and frozen gold; blocked candidates undergo gate checks
only. Construction never runs from `make demo`. Session IDs are presentation
identifiers, not invented production request UUIDs. Metric truth remains the
unchanged `docs/EVALUATION.json`.

The static UI uses safe DOM APIs, a self-only CSP, responsive layouts, accessible
controls and local assets. There is no live fallback, raw SQL input, audit-history
fetch or execution during replay. Curated examples do not establish prevalence.

## Step 12 optional remote adapter

GeminiClient implements the existing LLMClient contract. Runtime lazily caches one
client across requests/corrections and closes it at shutdown. Provider selection
is server-owned; defaults stay disabled. There is no fallback.

A lock serializes cap check, non-refundable reservation and SDK generation.
Failures/timeouts consume slots because the remote service may have received the
request. Default cap 5, hard ceiling 20; separate workers have separate budgets.
HttpRetryOptions(attempts=1), disabled automatic function calling, no tools and
disabled redirects prevent hidden generation loops. The fixed HTTPS Developer API
host and trust_env=False avoid URL/proxy overrides. Timeout seconds are mapped to
SDK milliseconds.

Installed google-genai 3.0.0 signatures, HttpOptions, GenerateContentConfig and
retry_args were inspected against official documentation:
https://googleapis.github.io/python-genai/ and https://github.com/googleapis/python-genai.
Leading system messages map to system_instruction; user/assistant map to
user/model content. Later system messages fail rather than being reordered.
Temperature is preserved; seed is omitted and reported as null. Response.model
identifies configured model selection, not an asserted resolved backend version.

Only one STOP candidate containing text is accepted. Thought parts are excluded;
tools, blocked/no-content and malformed results fail safely. Usage is returned
only when supplied by the provider. No raw SDK objects cross the adapter.
MockTransport tests exercise real SDK serialization and the existing retry/API
boundaries. No optional live Gemini test was added.
