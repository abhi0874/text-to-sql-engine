export UV_CACHE_DIR := $(CURDIR)/.cache/uv
export PRE_COMMIT_HOME := $(CURDIR)/.cache/pre-commit
export UV_PYTHON_DOWNLOADS := never

.PHONY: sync db-up db-down lint format typecheck test test-unit check run
sync:
	uv sync --locked --all-groups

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
	uv run mypy src tests eval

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

.PHONY: gate-test gate-fuzz
gate-test:
	uv run pytest tests/gate tests/integration/test_gate_pg.py tests/security/test_gate_rejections.py -q

gate-fuzz:
	HYPOTHESIS_PROFILE=gate-acceptance uv run pytest tests/gate/test_fuzz.py -q --hypothesis-show-statistics

.PHONY: execution-test
execution-test:
	uv run pytest tests/execution -q

.PHONY: generation-test live-llm-smoke
generation-test:
	uv run pytest tests/generation -q
live-llm-smoke:
	uv run pytest tests/live -m live_llm -q -s

.PHONY: retry-test
retry-test:
	uv run pytest tests/retry -q

.PHONY: api-test audit-init
api-test:
	uv run pytest tests/api -q

audit-init:
	uv run python -m text2sql.audit.setup

.PHONY: eval-validate eval-review eval-smoke eval-security
eval-validate:
	uv run python -m eval.harness validate

eval-review:
	uv run python -m eval.harness review

eval-smoke:
	uv run python -m eval.harness smoke

eval-security:
	uv run python -m eval.harness security

.PHONY: eval-live-inspect eval-live-catalog eval-live-security eval-live-matrix eval-live-validate eval-live-report
eval-live-inspect:
	uv run python -m text2sql.evaluation.live_cli inspect

eval-live-catalog:
	uv run python -m text2sql.evaluation.live_cli prepare-catalog

eval-live-security:
	uv run python -m text2sql.evaluation.live_cli security

eval-live-matrix:
	uv run python -m text2sql.evaluation.live_cli matrix

eval-live-validate:
	uv run python -m text2sql.evaluation.live_cli validate-results

eval-live-report:
	uv run python -m text2sql.evaluation.live_cli report

.PHONY: demo
demo:
	@echo "Offline recorded demo: http://127.0.0.1:8000/demo"
	uv run uvicorn text2sql.api.app:app --host 127.0.0.1 --port 8000

.PHONY: container-reset container-up coverage offline-check demo-test
# Explicit destructive fixture reset; never part of ordinary application startup.
container-reset: db-up
	docker compose build setup
	docker compose run --rm setup

container-up:
	docker compose up -d --build --wait app

coverage:
	uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85

offline-check:
	TEXT2SQL_OFFLINE_TESTS=1 uv run python scripts/check_offline_collection.py

demo-test:
	uv run pytest tests/demo -q
	node --test tests/demo/ui.test.cjs
