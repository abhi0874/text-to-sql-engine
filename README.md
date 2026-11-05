# Text-to-SQL Engine with Schema Pruning and AST Security Guardrails

A local-first project for answering business questions over relational data.
The planned engine combines schema pruning, LLM SQL generation, deterministic AST
validation, and controlled PostgreSQL execution. Steps 0–3 implement configuration, JSON logging, safe errors, a database-backed
health API, a synthetic enterprise schema, separate database roles, and an offline
schema catalog with incremental refresh, and bounded schema pruning.

No measured accuracy, latency, pruning, or safety results exist yet. No generated
SQL is accepted or executed, and no LLM or embedding model is invoked.

## Stack and prerequisites

Python 3.11+ (use a Python version supported by the locked ML wheels), uv,
Docker with Compose, and Git. The stack includes FastAPI, Pydantic v2,
pydantic-settings, psycopg 3, PostgreSQL 17 with pgvector, sqlglot, PyYAML,
and sentence-transformers. sqlglot and PyYAML are reserved for later steps; sentence-transformers is optional
for local catalog embeddings.
All dependencies are free; no hosted model account is needed.

## Local setup

Run from the repository root. Keep caches local:

```sh
export UV_CACHE_DIR="$PWD/.cache/uv"
export PRE_COMMIT_HOME="$PWD/.cache/pre-commit"
export UV_PYTHON_DOWNLOADS=never
uv sync --all-groups
uv lock --check
cp .env.example .env
# Edit .env if using a different local port or credentials.
docker compose config
make db-reset
docker compose ps
```

The example credentials are intentionally fake and for local use only. The port
binds to loopback. PostgreSQL data persists in a named volume; `docker compose down`
stops the service without deleting its data. The init script enables vector only
when initializing a new data volume. For an existing database, apply it explicitly:

```sh
docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
SELECT extname, extversion FROM pg_extension WHERE extname = 'vector';
SQL
```

Start the API and call it from another terminal:

```sh
uv run uvicorn text2sql.api.app:app --reload
curl --fail-with-body http://127.0.0.1:8000/health
```

A working database returns `{"status":"healthy"}`. Unavailable PostgreSQL returns
HTTP 503 with a stable public error. Missing or malformed configuration fails
application startup. Importing the module alone does not require configuration.

## Verification

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pre-commit run --all-files
uv run pytest tests/unit -q
uv run pytest -q
uv run pytest --cov=src/text2sql --cov-report=term-missing
uv run python -c "import text2sql; from text2sql.api.app import app; print(app.title)"
```

The full suite requires PostgreSQL and checks both `/health` and the installed
vector extension. It does not skip integration tests when the database is missing.
Unit tests can run separately while the database is unavailable; those results do
not constitute full acceptance. No tests contact LLM services or load model weights.
Pre-commit hooks use locked tools from uv. `--all-files` checks Git-tracked files;
new files must be added to Git first. Optionally run `uv run pre-commit install`.
The Makefile provides `sync`, `db-up`, `db-down`, `lint`, `format`, `typecheck`,
`test`, `test-unit`, `check`, `db-reset`, and `run`.

## Without Docker

Install PostgreSQL 17 and a matching pgvector extension using the official
[pgvector installation instructions](https://github.com/pgvector/pgvector#installation).
Start your local PostgreSQL service. Using an administrator account, create a
local development user and database (`createuser --pwprompt` and `createdb --owner`
can be used); choose your own local credentials. Connect to that database as an
administrator and run `CREATE EXTENSION IF NOT EXISTS vector;`. Set `DATABASE_URL`
in your environment or `.env` to its PostgreSQL URL, including database name,
then run the same API and test commands. Use the stable database/bootstrap name `text2sql_local`, and configure the three
connection URLs below. Apply the role-specific rules from `docker/project_hba.conf`
to this dedicated development server's authentication configuration and reload it;
do not alter an unrelated shared server. Then run `uv run python -m text2sql.seed.load`.
Docker-specific commands do not apply to this path.

Design decisions and scope are in [docs/DESIGN.md](docs/DESIGN.md).

## Step 1 synthetic database

This is a fully synthetic dataset, **not a public benchmark**. No real personal
or company data is used. The `business` schema connects customers/accounts, sales,
products/inventory/procurement, HR, finance, and support/service. Table definitions
are dependency ordered in `src/text2sql/seed/tables.txt`; generation and loading are
packaged alongside them so installation and coverage include the tooling.

Copy `.env.example` only on first setup. For an existing Step 0 `.env`, retain its
local host/port and bootstrap credentials under `BOOTSTRAP_DATABASE_URL`, change
`DATABASE_URL` to the `text2sql_app` login, and add `QUERY_DATABASE_URL` for
`text2sql_query`. Supply passwords locally; do not commit them. All three URLs
must identify the same loopback `text2sql_local` database. Role/schema/database
names are deliberate stable identifiers. Port selection remains configurable.

`make db-reset` starts the existing Compose database and atomically **destroys and
rebuilds only the marked `business` schema**, including all its data. It also
updates project roles and database ACLs, ensures vector, loads fixtures, and
prints verified table/row counts, seed, and a dataset SHA-256 fingerprint. It
refuses unmarked business schemas and unrelated database names/hosts. Do not
store valuable data in this fixture schema. Failed loads roll back the old schema.

Set `DATA_SEED` (default 42) and `DATA_SCALE` (1–20, default 1) in `.env` or the
environment. The same generator version, seed, and scale produce the same logical
data; no wall-clock time, external datasets, network providers, or model weights
are used. Dates begin in 2024. Fingerprints normalize money to two decimal places
and order records explicitly. Scale changes are for development, not benchmarks.

The application role has CONNECT and restricted catalog DML; `/health` uses it. The query role has
CONNECT, business-schema USAGE, and SELECT only, plus default read-only sessions.
Neither role owns objects or inherits other roles. The bootstrap owner is used
only for setup and integrity tests. Container authentication rules restrict the
two roles to the project database, including Unix sockets.

```sh
make db-reset
uv run pytest tests/integration tests/security -q
uv run pytest tests/unit/test_dataset.py::test_determinism -q
uv run pytest --cov=src/text2sql --cov-report=term-missing
```

Integration tests intentionally rebuild the local synthetic fixture and verify
rollback; run them only against the dedicated project database. Permission tests
send raw SQL directly to PostgreSQL with read-only mode disabled. No AST gate, SQL generation, safe query executor, end-to-end SQL evaluation set, or UI exists.

## Step 2 catalog (offline by default)

After configuring the three local connection URLs, run:

```sh
make db-reset
make catalog-refresh
make catalog-refresh
```

Reset now initializes and clears `catalog.entries` and `catalog.state` atomically
with the business fixture. Catalog refresh uses the normal application role; it
never uses bootstrap credentials. The second unchanged refresh reports zero new
descriptions and embeddings. Per-object fingerprints detect additions, deletions,
and changes; column changes also invalidate their table representation. Removed
objects are deleted. A failed refresh rolls back entries and the current schema
fingerprint together. Missing configured schemas and missing table fixtures fail
rather than publishing an incomplete catalog.

The version-controlled `src/text2sql/catalog/descriptions.json` contains reviewed
structural descriptions for every Step 1 table. A minimal completion protocol
serves these locally. Column descriptions are deterministic renderings of actual
PostgreSQL types, nullability, defaults, comments, and key membership. Neither
provider invents undocumented business semantics or calls a network LLM.

`EMBEDDING_PROVIDER=fake` and `EMBEDDING_DIMENSION=16` are defaults. Hash-based fake
vectors are repeatable test data, **not semantic embeddings**. Ordinary tests and
catalog acceptance need no Ollama, Gemini, Hugging Face access, or model download.
Fake-vector runs do not establish semantic retrieval quality. Step 3 provides a
separate opt-in real-model retrieval benchmark.

An optional sentence-transformers adapter exists. To use a model you already have
locally, set `EMBEDDING_PROVIDER=sentence-transformers`, `EMBEDDING_MODEL` to its
local directory, `EMBEDDING_REVISION` to an explicit revision/version you manage,
and `EMBEDDING_DIMENSION` to its output dimension. Keep
`EMBEDDING_LOCAL_FILES_ONLY=true` (the default). No model name is hardcoded, and
model loading is lazy. Missing local files, invalid dimensions, and malformed
vectors fail explicitly; the adapter never falls back to fake vectors. If you
replace local model files, update the revision to invalidate stored vectors.
A user may explicitly disable local-files-only, but acceptance never does so.

`CATALOG_SCHEMAS` is a JSON array of allowed business schemas, defaulting to
`["business"]`. System, public, and catalog implementation schemas are rejected.
The application role can manage catalog rows but cannot create/drop catalog tables;
the query role cannot access catalog storage. Stored vectors have dimension checks
and provider/model/version provenance. Changing provider, dimension, or description
revision forces a refresh of affected catalog state.

```sh
uv run pytest tests/unit/test_catalog_models.py -q
uv run pytest tests/integration/test_catalog_pg.py -q
uv run pytest tests/security -q
uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85
```

Integration tests reset the disposable local fixture, and DDL probes roll back.
Run `make catalog-refresh` afterward to populate a catalog cleared by reset tests.
Step 3 retrieval and pruning are described below; the Step 4 AST gate remains unimplemented.

## Step 3 schema pruning

The application role embeds a question once, ranks **table-only** catalog vectors
with PostgreSQL cosine distance, connects selected concepts through bounded FK
paths, and ranks columns only inside the final table set. Output includes scores,
semantic/bridge reasons, retained keys, selected FK edges, disconnected components,
and compact schema text. This is schema context, not a SQL-generation prompt.
No SQL generation or end-to-end SQL accuracy has been measured.

Defaults: top 5 tables, at most 3 FK hops per connection, at most 12 final tables,
2 optional semantic columns per table, and at most 8 columns total per table.
Bridge tables retain keys only unless explicitly configured otherwise. Required
PK and selected join columns always survive; an impossible mandatory-column budget
fails explicitly. Unconnected tables remain visible as separate components, with
no invented relationship or cartesian-join recommendation. The query role never
gets catalog access.

Run deterministic tests with no model files or network model services:

```sh
uv run pytest tests/unit/test_pruning_algorithms.py tests/unit/test_pruning_evaluation.py -q
uv run pytest tests/integration/test_pruning_pg.py -q
uv run pytest tests/security -q
uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85
```

### Explicit local semantic evaluation

The fixed, manually reviewed benchmark is `eval/benchmarks/retrieval-v1.json`: 36
questions spanning six synthetic-schema domains, with table labels and no gold SQL.
It is not a public benchmark or the later end-to-end SQL evaluation set. Labels are
written independently of retrieval output and are not adjusted to improve scores.

Select a free model and verify its license. In ignored `.env`, set `EMBEDDING_MODEL`
and `EMBEDDING_REVISION` to a pinned model ID/revision. Set `EVALUATION_TOKENIZER`
and `EVALUATION_TOKENIZER_REVISION` to a matching locally cached tokenizer. Keep
`EMBEDDING_PROVIDER=fake` for the default catalog workflow. Model acquisition is a
separate, explicit setup action; neither tests nor `pruning-eval` downloads files.
The following one-time command can cache a reviewed model into this repository:

```sh
export HF_HOME="$PWD/.cache/huggingface"
uv run python - <<'PYMODEL'
from huggingface_hub import snapshot_download
from text2sql.catalog.embeddings import CatalogSettings
s = CatalogSettings()
assert s.embedding_model and s.embedding_revision
snapshot_download(s.embedding_model, revision=s.embedding_revision,
    allow_patterns=["*.json", "*.txt", "1_Pooling/*.json", "model.safetensors"])
PYMODEL
```

Commit implementation and benchmark changes before recording results. Then set
`EMBEDDING_DIMENSION` to the model's actual output dimension and run explicitly:

```sh
export HF_HOME="$PWD/.cache/huggingface"
export XDG_CACHE_HOME="$PWD/.cache"
export MPLCONFIGDIR="$PWD/.cache/matplotlib"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
# Set this in your shell to the configured model's output dimension:
# export EMBEDDING_DIMENSION=<dimension>
EMBEDDING_PROVIDER=sentence-transformers make catalog-refresh
EMBEDDING_PROVIDER=sentence-transformers make pruning-eval
```

Provider-only refresh reuses unchanged descriptions and re-embeds them transactionally.
Evaluation checks exact catalog/question provenance and uses the same question vector
for all rankings. Results record recall@3/5/8/10, coverage after expansion from top-5,
bridge counts, token counts/reduction distributions, and every question's result.
Token counts use the named Transformers tokenizer without truncation or special
tokens; they are **schema-context counts under that tokenizer**, not exact counts
for a future SQL-generation model. There is no pass threshold for semantic recall.

Result names contain benchmark version, code revision, and a content hash; historical
files are not overwritten. Committed JSON contains no credentials or absolute model
paths. Model IDs or repository-relative model directories are supported for recorded
runs. Commit generated result files before another recorded run. To restore default
fake catalog vectors, run `EMBEDDING_PROVIDER=fake EMBEDDING_DIMENSION=16 make catalog-refresh`.

### Recorded semantic retrieval result

The committed [Step 3 result JSON](eval/results/synthetic-schema-retrieval-v1-834db47b55cf-44b95333a6ce.json)
records all 36 questions of the custom synthetic-schema benchmark under code revision
`834db47b55cf526e0424b09954db0230d4cd829d`. It uses
`sentence-transformers/all-MiniLM-L6-v2`, pinned to
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, with 384 dimensions and
sentence-transformers 5.7.0. The official model metadata identifies an
[Apache-2.0 license](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2).
The model was cached explicitly; the measured run used local files only.

| Measurement | Recorded result |
|---|---:|
| Macro table recall@3 | 62.50% |
| Macro table recall@5 | 70.93% |
| Macro table recall@8 | 76.44% |
| Macro table recall@10 | 80.69% |
| Gold-table coverage after expanding top-5 | 82.82% |
| Mean bridge / final table count | 0.69 / 5.69 |
| Disconnected questions | 2 of 36 |
| Mean / median schema-context token reduction | 93.30% / 93.42% |
| Minimum / maximum reduction | 91.08% / 94.57% |
| Mean full / pruned context tokens | 6,111 / 409.25 |

Token counts use that model's pinned tokenizer with Transformers 5.22.1, without
truncation or special tokens. They do not measure a future SQL-generation model's
prompt usage. These retrieval results are incomplete: for example, the question
about ordered quantities by customer segment retrieved several item tables but
missed customers and segments in the initial top-5. FK expansion cannot reliably
recover concepts that retrieval omitted. No labels were changed after measurement,
and no SQL-generation accuracy or public leaderboard result is claimed.

The local database is left with these real catalog embeddings. The documented fake
refresh command remains available for deterministic tests. Docker must be running
and its installed CLI/Compose plugin available on your shell's PATH.
