# COMPLETION REPORT — Status: PASS

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Step 5 only, preserving the staged approved Step 4 implementation. No commit or
push created. Source changes: `src/text2sql/execution/` (__init__, executor,
explain, models, pool, settings, values); tests: `tests/execution/` (__init__,
test_unit, test_pg); configuration/docs: `.env.example`, Makefile, README,
DESIGN, THREAT_MODEL, `docs/evidence/step5-cost-calibration.json`, and this report.
No Step 6 generation, Step 7 retry, or Step 8 API/audit code was added.

## Results

- 518 passed, 0 failed, 0 skipped; all 396 prior tests remain passing.
- Production coverage: 96.26%.
- Execution-package coverage: 100.00% (280/280 statement/branch opportunities).
- Execution unit tests: 65 passed. PostgreSQL execution tests: 57 passed,
  including all 48 supported analytical corpus cases.
- Existing security suite: 127 passed. Catalog/pruning/gate regression: 167 passed.
- Dataset: 67 tables, 7,688 rows, approved fingerprint preserved.
- Health: live HTTP 200 against real local PostgreSQL; temporary server stopped.

## Design and safety ordering

The public SafeQueryExecutor always invokes Step 4, validates accepted-result
invariants, and uses only accepted safe_sql. The enforced order is gate → acquire
query-role connection → explicit READ ONLY / REPEATABLE READ transaction → local
timeout and trusted search_path → EXPLAIN JSON → cost comparison → server-cursor
execution → bounded fetch → cursor/transaction/checkout cleanup → success result.
Ordering spies and real integration tests cover rejection before checkout and
cost rejection before any analytical cursor execution.

Defaults: text2sql_query credentials only; pool min 1 / max 2; bounded queue 8;
startup/acquisition timeout 3 seconds; statement_timeout 3000 ms; row cap 100;
maximum root Total Cost 500 planner units. The 48-query pre-implementation
calibration measured costs 0.01–253.92; this threshold is dataset/statistics
dependent and is not milliseconds. The existing loader already runs ANALYZE.
No runtime privileges or seed code were changed.

## Actual runtime proofs

The integration output below was produced inside real executor transactions and
through test-only direct query-role connections where independent DB verification
requires it. The DELETE proof never acquires a connection or executes that SQL.
The timeout test uses pg_sleep only in test code; the production gate still blocks it.

- Query identity: text2sql_query; transaction_read_only=on even after default off;
  statement_timeout=3s; search_path=pg_catalog.
- Allowed query: SELECT id FROM "business".customers LIMIT 100; cost 2.67,
  threshold 500.0.
- Forced cost rejection: cost 2.67 > threshold 0.01; cost_limit_exceeded;
  actual cursor execution calls=0.
- Runtime row cap proof: gate LIMIT 100, runtime cap 10, returned 10, truncated=true.
- Raw INSERT with read-only default disabled: PostgreSQL InsufficientPrivilege;
  catalog.entries and catalog.state also denied.
- Timeout, cost rejection, SQL execution error, injected internal error, and Python
  interruption all leave the same backend reusable and IDLE; subsequent facade
  queries succeed. Pool acquisition timeout and closed-pool outcomes are tested.
- Typed outcomes preserve gate violations and return fixed errors, no partial rows,
  credentials, driver messages, or tracebacks. No retry logic is present.

## Actual mandatory command output (trimmed)

Outputs below are from the final code checks. The subsequent changes were
acceptance documentation only, followed by another pre-commit run. Local caches
and fixture connection settings come from the environment; no real port or
credentials are embedded in implementation. Catalog tests use the fake provider.

```text
$ docker compose up -d --wait db
 Container text-to-sql-db-1 Running
 Container text-to-sql-db-1 Waiting
 Container text-to-sql-db-1 Healthy
```

```text
$ docker compose ps
NAME               IMAGE                          COMMAND                  SERVICE   CREATED        STATUS
text-to-sql-db-1   pgvector/pgvector:0.8.0-pg17   "docker-entrypoint.s…"   db        40 hours ago   Up 15 minutes (healthy)
```

```text
$ uv sync --all-groups
Resolved 110 packages in 3ms
Checked 85 packages in 1ms
```

```text
$ uv lock --check
Resolved 110 packages in 3ms
```

```text
$ uv run ruff check .
All checks passed!
```

```text
$ uv run ruff format --check .
75 files already formatted
```

```text
$ uv run mypy src tests
Success: no issues found in 69 source files
```

```text
$ uv run pre-commit run --all-files
ruff lint................................................................Passed
ruff format..............................................................Passed
trailing whitespace......................................................Passed
final newline............................................................Passed
YAML syntax..............................................................Passed
merge conflicts..........................................................Passed
```

```text
$ make db-reset
docker compose up -d --wait db
 Container text-to-sql-db-1 Running
 Container text-to-sql-db-1 Waiting
 Container text-to-sql-db-1 Healthy
uv run python -m text2sql.seed.load
{"fingerprint": "a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3", "rows": 7688, "seed": 42, "tables": 67}
```

```text
$ make catalog-refresh
uv run python -m text2sql.catalog.refresh
{"schema_fingerprint":"e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9","added":322,"changed":0,"removed":0,"unchanged":0,"descriptions":322,"embeddings":322,"total":322}
```

```text
$ uv run pytest tests/integration/test_catalog_pg.py tests/integration/test_pruning_pg.py tests/gate -q
167 passed in 9.93s
```

```text
$ uv run pytest tests/execution/test_unit.py -q -s
..................................DELETE: gate_rejected; EXPLAIN calls=0; execution calls=0
...............................
65 passed in 0.08s
```

```text
$ uv run pytest tests/execution/test_pg.py -q -s
................................................executor transaction: (('text2sql_query',), ('on',), ('3s',), ('pg_catalog',))
allowed: SELECT id FROM "business".customers LIMIT 100 cost= 2.67 threshold= 500.0
.cost rejection: 2.67 0.01 cost_limit_exceeded execution calls= 0
cost rejection recovery: same backend IDLE; subsequent executor query succeeded
.row cap: gate limit= 100 runtime cap=10 returned= 10 truncated= True
.timeout: PostgreSQL QueryCanceled; rollback IDLE; same backend reused successfully
.database/internal/interruption recovery: same backend IDLE; subsequent executor query succeeded
.query role: text2sql_query raw INSERT: InsufficientPrivilege; catalog entries/state: InsufficientPrivilege
.DELETE: gate_rejected; pool checkouts=0; EXPLAIN=0; execution=0
...
57 passed in 0.61s
```

```text
$ uv run pytest tests/security -q
127 passed in 0.23s
```

```text
$ uv run pytest -q
518 passed in 12.26s
```

```text
$ uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85
collected 518 items
Name                                    Stmts   Miss Branch BrPart  Cover   Missing
-----------------------------------------------------------------------------------
src/text2sql/__init__.py                    0      0      0      0   100%
src/text2sql/api/__init__.py                0      0      0      0   100%
src/text2sql/api/app.py                    30      0      0      0   100%
src/text2sql/catalog/__init__.py            0      0      0      0   100%
src/text2sql/catalog/descriptions.py       48      0     14      0   100%
src/text2sql/catalog/embeddings.py         77      0     18      0   100%
src/text2sql/catalog/introspection.py      24      0     10      0   100%
src/text2sql/catalog/models.py             44      0      4      0   100%
src/text2sql/catalog/refresh.py            48      1     10      1    97%   145
src/text2sql/catalog/storage.py            14      0      2      0   100%
src/text2sql/config.py                     21      0      4      0   100%
src/text2sql/db.py                         16      1      2      1    89%   25
src/text2sql/errors.py                     11      0      0      0   100%
src/text2sql/execution/__init__.py          4      0      0      0   100%
src/text2sql/execution/executor.py         80      0      8      0   100%
src/text2sql/execution/explain.py          24      0     12      0   100%
src/text2sql/execution/models.py           31      0      0      0   100%
src/text2sql/execution/pool.py             36      0      4      0   100%
src/text2sql/execution/settings.py         29      0      4      0   100%
src/text2sql/execution/values.py           28      0     20      0   100%
src/text2sql/gate/__init__.py               2      0      0      0   100%
src/text2sql/gate/complexity.py            19      0      6      0   100%
src/text2sql/gate/functions.py             25      1     20      2    93%   59->63, 62
src/text2sql/gate/joins.py                 13      0      8      0   100%
src/text2sql/gate/limit.py                 31      0     20      0   100%
src/text2sql/gate/models.py                49      0      0      0   100%
src/text2sql/gate/parser.py                85      5     56      5    93%   120, 144, 146, 150, 165
src/text2sql/gate/policy.py                51      0     18      0   100%
src/text2sql/gate/resolver.py             236      8    140      8    96%   124, 128, 145, 192, 198, 261, 317, 325
src/text2sql/gate/validator.py             41      0      4      0   100%
src/text2sql/logging.py                    15      0      0      0   100%
src/text2sql/pruning/__init__.py            0      0      0      0   100%
src/text2sql/pruning/columns.py            33      0     18      1    98%   26->24
src/text2sql/pruning/context.py            19      0      4      0   100%
src/text2sql/pruning/evaluation.py         96     15     26      3    85%   76, 181-232, 259
src/text2sql/pruning/graph.py              71      0     34      2    98%   27->25, 103->101
src/text2sql/pruning/metrics.py            30      0      8      0   100%
src/text2sql/pruning/models.py             39      0      2      0   100%
src/text2sql/pruning/retrieval.py          65      2     18      2    95%   67, 105
src/text2sql/seed/__init__.py               0      0      0      0   100%
src/text2sql/seed/dataset.py               68      0     26      0   100%
src/text2sql/seed/load.py                 100     15     48     10    83%   38, 42, 47, 49, 51, 64, 73, 82, 206, 218-224, 230
-----------------------------------------------------------------------------------
TOTAL                                    1653     48    568     35    96%
Required test coverage of 85% reached. Total coverage: 96.26%
============================= 518 passed in 12.28s =============================
```

```text
$ uv run python .cache/step4/health.py
GET /health
HTTP 200
{"status":"healthy"}
```

## Acceptance criteria

| Criterion | Status | Evidence |
| --- | --- | --- |
| A: previous steps | PASS | 396 prior tests retained, approved fingerprint, regression and health output |
| B: mandatory gate | PASS | Gate ordering and inconsistent-result unit tests; rejected DELETE does no checkout |
| C: dedicated pool | PASS | Explicit lifecycle, query-only DSN validation, current/session user verification, bounded acquisition |
| D: READ ONLY | PASS | Actual executor reports on after session default explicitly disabled |
| E: timeout | PASS | Actual configured 3s; 10ms test cancellation; same-backend reuse and restored timeout |
| F: EXPLAIN | PASS | JSON/non-ANALYZE plans; malformed plan tests; calibration; forced low-threshold rejection with zero execution |
| G: row cap | PASS | Named server cursor, cap+1 fetch, 100/10/10/truncated proof |
| H: database defense | PASS | Actual query identity, independent INSERT and catalog access denial, unchanged security suite |
| I: cleanup | PASS | Success/failure contexts; same PID reused after timeout, cost, database, internal and interruption cases |
| J: typed outcomes | PASS | Stable sanitized codes, preserved gate classification, JSON-safe results, no retry |
| K: quality | PASS | All static/hooks/tests pass, zero skips, coverage above 85% |
| L: documentation | PASS | README/DESIGN/threat model/configuration updated; cost not time; Step 6+ absent |

## Audit and known limitations

No production raw execution API, EXPLAIN ANALYZE, unbounded analytical fetchall,
app/admin pool credentials, new grants, secret files, hardcoded local port,
TODO/FIXME, skipped required tests, LLM implementation, or retry implementation
was introduced. Existing query-role permissions, seed loader, catalog/pruning,
API and Step 4 code/tests remain unchanged. Staged Step 4 changes remain staged.

No outstanding test/check failures. Limitations: row cap bounds row count, not
individual value/array size; timeout is per statement, not total request time;
planner estimates cannot eliminate resource abuse; caller-provided catalog
freshness and trusted server definitions remain assumptions. Snapshot acquisition
is separate from the executor transaction. Python KeyboardInterrupt propagates
after cleanup; PostgreSQL cancellation returns a typed failure. Step 4 unsupported
features remain unsupported. Pool background diagnostics are deliberately sanitized,
trading diagnostic detail for no credential/error leakage. No universal safety,
capacity, latency, or SQL-generation accuracy claim is made.

Step 6+ remain unimplemented.

## Repository state

```text
$ git status --short
M  .env.example
M  Makefile
M  README.md
M  docs/DESIGN.md
A  docs/STEP4_ACCEPTANCE.md
A  docs/STEP5_ACCEPTANCE.md
A  docs/THREAT_MODEL.md
A  docs/evidence/step5-cost-calibration.json
A  policies/README.md
A  policies/gate.schema.json
A  policies/gate.yaml
M  pyproject.toml
A  src/text2sql/execution/__init__.py
A  src/text2sql/execution/executor.py
A  src/text2sql/execution/explain.py
A  src/text2sql/execution/models.py
A  src/text2sql/execution/pool.py
A  src/text2sql/execution/settings.py
A  src/text2sql/execution/values.py
A  src/text2sql/gate/__init__.py
A  src/text2sql/gate/complexity.py
A  src/text2sql/gate/functions.py
A  src/text2sql/gate/joins.py
A  src/text2sql/gate/limit.py
A  src/text2sql/gate/models.py
A  src/text2sql/gate/parser.py
A  src/text2sql/gate/policy.py
A  src/text2sql/gate/resolver.py
A  src/text2sql/gate/validator.py
A  tests/__init__.py
A  tests/conftest.py
A  tests/execution/__init__.py
A  tests/execution/test_pg.py
A  tests/execution/test_unit.py
A  tests/gate/__init__.py
A  tests/gate/corpus.py
A  tests/gate/test_boundaries.py
A  tests/gate/test_fuzz.py
A  tests/gate/test_policy.py
A  tests/gate/test_sqlglot_contract.py
A  tests/gate/test_valid.py
A  tests/integration/test_gate_pg.py
A  tests/security/test_gate_rejections.py
M  uv.lock
```
