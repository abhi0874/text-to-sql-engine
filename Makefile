export UV_CACHE_DIR := $(CURDIR)/.cache/uv
export PRE_COMMIT_HOME := $(CURDIR)/.cache/pre-commit
export UV_PYTHON_DOWNLOADS := never

.PHONY: sync db-up db-down lint format typecheck test test-unit check run
sync:
	uv sync --all-groups

db-up:
	docker compose up -d --wait db

db-down:
	docker compose down

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy src tests

test:
	uv run pytest -q

test-unit:
	uv run pytest tests/unit -q

check: lint typecheck test
	uv run pre-commit run --all-files

run:
	uv run uvicorn text2sql.api.app:app --reload

.PHONY: db-reset
db-reset: db-up
	uv run python -m text2sql.seed.load

.PHONY: catalog-refresh
catalog-refresh:
	uv run python -m text2sql.catalog.refresh

.PHONY: pruning-eval
pruning-eval:
	uv run python -m text2sql.pruning.evaluation
