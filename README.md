# Text-to-SQL Engine with Schema Pruning and AST Security Guardrails

A local-first project for answering business questions over relational data.
The planned engine combines schema pruning, LLM SQL generation, deterministic AST
validation, and controlled PostgreSQL execution. Step 0 implements only the
foundation: configuration, JSON logging, safe errors, and a database-backed health API.

No measured accuracy, latency, pruning, or safety results exist yet. No generated
SQL is accepted or executed, and no LLM or embedding model is invoked.

## Stack and prerequisites

Python 3.11+ (use a Python version supported by the locked ML wheels), uv,
Docker with Compose, and Git. The stack includes FastAPI, Pydantic v2,
pydantic-settings, psycopg 3, PostgreSQL 17 with pgvector, sqlglot, PyYAML,
and sentence-transformers. The last three are reserved for future steps.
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
docker compose up -d --wait db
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
`test`, `test-unit`, `check`, and `run`.

## Without Docker

Install PostgreSQL 17 and a matching pgvector extension using the official
[pgvector installation instructions](https://github.com/pgvector/pgvector#installation).
Start your local PostgreSQL service. Using an administrator account, create a
local development user and database (`createuser --pwprompt` and `createdb --owner`
can be used); choose your own local credentials. Connect to that database as an
administrator and run `CREATE EXTENSION IF NOT EXISTS vector;`. Set `DATABASE_URL`
in your environment or `.env` to its PostgreSQL URL, including database name,
then run the same API and test commands. This is a development account, not the
future restricted query role. Docker-specific commands do not apply to this path.

Design decisions and scope are in [docs/DESIGN.md](docs/DESIGN.md).
