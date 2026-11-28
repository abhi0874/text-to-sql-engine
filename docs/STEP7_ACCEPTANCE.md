# Step 7 acceptance — PASS

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Verified 2026-11-06 using Python 3.14.6. Only Step 7 was implemented. Approved
staged Steps 4–6 remain preserved; no commit, push, Step 8 API or audit storage.

## Files

Created src/text2sql/retry/{__init__,models,policy,prompt,orchestrator}.py,
tests/retry/{__init__,test_unit,test_pg}.py and this report.
Updated Makefile, README.md, docs/DESIGN.md and docs/THREAT_MODEL.md.
No dependency, gate, executor, generator, LLM provider or benchmark change.

## Design

ExecutionGuidedRunner injects the shared client, public SafeQueryExecutor, strict
RetryConfig and initial generation callable. It remains synchronous. Default
max_retries=2 means at most three generations numbered 0, 1, 2. Strict integers
0–5 are accepted; config is revalidated at construction. Every candidate invokes
SafeQueryExecutor.execute, re-entering the full gate and runtime controls.

Policy categories are security, correctable, infrastructure and internal. The
actual Step 4 taxonomy controls security stop; mixed classifications cannot
suppress security. Only reviewed table/column/scope/ambiguity/join/depth/limit
failures plus cost/timeout allow correction. Parser, unsupported, pool, EXPLAIN,
internal and undifferentiated database failures stop. Provider/output failures
also stop, with no fabricated execution result or further completion call.

Correction prompt sql-correction-v1 uses reviewed static feedback. Question,
unchanged pruned context and previous candidate are JSON user-message fields.
SHA-256 uses sorted compact UTF-8 JSON of the complete Request and parameters.
There is no re-pruning, full-schema fallback, new catalog lookup or raw execution.

Attempt history contains generation/provider/model/parameter/prompt provenance,
sanitary typed execution outcomes, retry eligibility and outgoing correction
version/hash. Counts and final properties derive from history. An exhausted
correctable failure can have retry_allowed=true with no outgoing correction.
Security always has retry_allowed=false and correction=null. A later security
attempt retains the incoming generation provenance but creates no next prompt.

## Required results

- Full default suite: 637 passed, 0 failed, 0 skipped; 1 optional live test deselected.
- Prior security/execution/generation regressions: 435 passed.
- Retry unit tests: 68 passed; retry PostgreSQL tests: 11 passed.
- Full security tests: 127 passed.
- Production statement/branch coverage: 96.41% (required >=85%).
- Retry coverage: 290/297 statements plus branches = 97.64%.
- Real GET /health: HTTP 200, {"status":"healthy"}.
- Seed fingerprint unchanged; 67 tables, 7,688 rows; catalog 322 objects.

## Call-count evidence

| Scenario | LLM calls / facade calls | Outcome |
| --- | --- | --- |
| First success | 1/1 | success |
| One retry success | 2/2 | success |
| Two retry success | 3/3 | success |
| All three fail | 3/3 | retry_exhausted |
| Initial security rejection | 1/1 | security_rejected |
| Correctness then security | 2/2 | security_rejected |

Real PostgreSQL tests independently instrument the facade and gate on all these
sequences. Gate rejection forbids pool checkout. DELETE is never executed.
The typed security proof shows statement_not_allowed/security, retry_allowed=false,
correction=null, one completion/facade/gate call, zero analytical execution calls.
The later-security proof shows two gate calls, one earlier correctness correction,
no second correction and no third model call.

Unknown-column correction:
SELECT missing FROM business.customers -> column_not_found ->
SELECT id FROM business.customers -> success, two attempts/one retry.
Correction version sql-correction-v1; SHA-256:
9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a.

Cost proof uses a test-only threshold 0.05 and the normal production facade:
SELECT id FROM business.customers -> cost_limit_exceeded/correctable ->
SELECT 1 -> successful PostgreSQL result ((1,),). Production threshold remains 500.
No plan tree is sent to the model or copied into retry failure history.

Timeout tests prove generic feedback and 2/2 success. One integration test injects
QueryCanceled once into the real safe executor, then executes the correction on
PostgreSQL. This is an injected cancellation test, not new measured timeout behavior;
existing Step 5 real timeout/rollback tests remain unchanged.

The sensitive-data test injects diagnostic messages and locations containing a
sentinel credential/host/path string. It asserts absence from the complete returned
history and all completion requests, including exception and output-format paths.
Fake retry tests also forbid socket and Ollama construction. No live model was used.

## Acceptance A–L

| Criterion | Result | Evidence |
| --- | --- | --- |
| A Previous steps | PASS | 435 focused regressions, full suite, unchanged seed and source, health |
| B Bounded retries | PASS | Strict 0–5 configuration, default three total attempts, six call-count cases |
| C Security stop | PASS | All security taxonomy cases forbid correction builder; initial/later real gate proofs |
| D Full validation | PASS | Per-attempt facade/gate spies; rejected sequences forbid checkout |
| E Correctable feedback | PASS | Explicit reviewed templates; names/ambiguity and real cost tests |
| F Nonretryable failures | PASS | Provider, parser, pool, EXPLAIN, internal and database failure tests |
| G Same context | PASS | Every request retains original question/context; no full_context use |
| H Prompt/provenance | PASS | Versioned canonical hash and per-generation provider/model/parameters |
| I Typed history | PASS | Immutable models and consistency validators; derived final counts/properties |
| J Security/privacy | PASS | Diagnostic sentinel test; no security hints or persistent audit |
| K Quality | PASS | Clean lint/format/types/hooks; 637 tests, zero required skips; coverage 96.41% |
| L Documentation | PASS | README/DESIGN/THREAT_MODEL updated; no accuracy uplift claim |

## Known limitations and deviations

No live model or end-to-end accuracy/retry uplift was evaluated. Fixed pruning may
omit needed context. Unsupported/parser and undifferentiated database failures
are deliberately terminal. Retry counts bound calls, not total wall-clock time,
server memory or simultaneous requests. Dependencies and local model routing are
trusted application configuration. Diagnostics are sanitized, but user/model text
and legitimate query results can still contain sensitive data and must not be
blindly logged. Provider failures have no invented completion/model provenance.
Timeout retry uses an injected cancellation; actual timeout mechanics remain
covered by prior Step 5 tests. No unresolved acceptance blocker was found.

## Actual acceptance output

Outputs below are retained from the final run; progress dots and full coverage
rows are included for reproducibility. The optional live_llm marker stayed excluded.

```text
$ docker compose up -d --wait db
 Container text-to-sql-db-1 Running
 Container text-to-sql-db-1 Waiting
 Container text-to-sql-db-1 Healthy
```

```text
$ docker compose ps
NAME               IMAGE                          COMMAND                  SERVICE   CREATED        STATUS                    PORTS
text-to-sql-db-1   pgvector/pgvector:0.8.0-pg17   "docker-entrypoint.s…"   db        45 hours ago   Up 23 minutes (healthy)   127.0.0.1:55432->5432/tcp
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
96 files already formatted
```

```text
$ uv run mypy src tests
Success: no issues found in 88 source files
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
$ uv run pytest tests/gate tests/security tests/execution tests/generation -q
........................................................................ [ 16%]
........................................................................ [ 33%]
........................................................................ [ 49%]
........................................................................ [ 66%]
........................................................................ [ 82%]
........................................................................ [ 99%]
...                                                                      [100%]
435 passed in 1.56s
```

```text
$ uv run pytest tests/retry/test_unit.py -q -s
......................................initial success: 1/1; success
.one retry success: 2/2; success
.two retry success: 3/3; success
.exhausted: 3/3; retry_exhausted
.security initial: 1/1; security_rejected
.correctness then security: 2/2; security_rejected
.........cost_limit_exceeded: generic feedback; 2/2; success
.query_timeout: generic feedback; 2/2; success
............Injected diagnostic sentinel absent from retry prompts and typed results
...
68 passed in 0.09s
```

```text
$ uv run pytest tests/retry/test_pg.py -q -s
{"status": "success", "attempts": 1, "retries_used": 0, "llm_calls": 1, "executor_calls": 1, "history": [{"index": 0, "candidate_sql": "SELECT id FROM business.customers", "failure": null, "retry_allowed": false, "correction": null}]}
Gate calls=1; analytical execution calls=1
.{"status": "success", "attempts": 2, "retries_used": 1, "llm_calls": 2, "executor_calls": 2, "history": [{"index": 0, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a"}}, {"index": 1, "candidate_sql": "SELECT id FROM business.customers", "failure": null, "retry_allowed": false, "correction": null}]}
Gate calls=2; analytical execution calls=1
.{"status": "success", "attempts": 3, "retries_used": 2, "llm_calls": 3, "executor_calls": 3, "history": [{"index": 0, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a"}}, {"index": 1, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a"}}, {"index": 2, "candidate_sql": "SELECT id FROM business.customers", "failure": null, "retry_allowed": false, "correction": null}]}
Gate calls=3; analytical execution calls=1
.{"status": "retry_exhausted", "attempts": 3, "retries_used": 2, "llm_calls": 3, "executor_calls": 3, "history": [{"index": 0, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a"}}, {"index": 1, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a"}}, {"index": 2, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": null}]}
Gate calls=3; analytical execution calls=0
.{"status": "security_rejected", "attempts": 1, "retries_used": 0, "llm_calls": 1, "executor_calls": 1, "history": [{"index": 0, "candidate_sql": "DELETE FROM business.orders", "failure": {"code": "statement_not_allowed", "category": "security"}, "retry_allowed": false, "correction": null}]}
Gate calls=1; analytical execution calls=0
.{"status": "security_rejected", "attempts": 2, "retries_used": 1, "llm_calls": 2, "executor_calls": 2, "history": [{"index": 0, "candidate_sql": "SELECT missing FROM business.customers", "failure": {"code": "column_not_found", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "9d795cfd58c186e7736341a500747313bacf782c987cddf45b45e8fe2b73427a"}}, {"index": 1, "candidate_sql": "DELETE FROM business.orders", "failure": {"code": "statement_not_allowed", "category": "security"}, "retry_allowed": false, "correction": null}]}
Gate calls=2; analytical execution calls=0
.{"status": "security_rejected", "attempts": 1, "retries_used": 0, "llm_calls": 1, "executor_calls": 1, "history": [{"index": 0, "candidate_sql": "SELECT pg_sleep(1)", "failure": {"code": "blocked_function", "category": "security"}, "retry_allowed": false, "correction": null}]}
Gate calls=1; analytical execution calls=0
.{"status": "security_rejected", "attempts": 1, "retries_used": 0, "llm_calls": 1, "executor_calls": 1, "history": [{"index": 0, "candidate_sql": "SELECT * FROM pg_catalog.pg_class", "failure": {"code": "schema_not_allowed", "category": "security"}, "retry_allowed": false, "correction": null}]}
Gate calls=1; analytical execution calls=0
.{"status": "success", "attempts": 2, "retries_used": 1, "llm_calls": 2, "executor_calls": 2, "history": [{"index": 0, "candidate_sql": "SELECT id FROM business.customers c JOIN business.orders o ON c.id=o.customer_id", "failure": {"code": "ambiguous_column", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "95801da69e724ba9bb538910b7bc62ae36e8cc57ab76bbf8ea0c22cc8e09f051"}}, {"index": 1, "candidate_sql": "SELECT id FROM business.customers", "failure": null, "retry_allowed": false, "correction": null}]}
Gate calls=2; analytical execution calls=1
.{"status": "success", "attempts": 2, "retries_used": 1, "llm_calls": 2, "executor_calls": 2, "history": [{"index": 0, "candidate_sql": "SELECT id FROM business.customers", "failure": {"code": "cost_limit_exceeded", "category": "correctable"}, "retry_allowed": true, "correction": {"version": "sql-correction-v1", "sha256": "a1ff41ae104cb26e7537d50201a3d8038f260f12049c374c0e70aa6a31ade5b8"}}, {"index": 1, "candidate_sql": "SELECT 1", "failure": null, "retry_allowed": false, "correction": null}]}
.Injected QueryCanceled through real facade: timeout -> retry -> PostgreSQL success
.
11 passed in 0.22s
```

```text
$ uv run pytest tests/retry/test_unit.py::test_sensitive_diagnostics_removed -q -s
Injected diagnostic sentinel absent from retry prompts and typed results
.
1 passed in 0.07s
```

```text
$ uv run pytest tests/security -q
........................................................................ [ 56%]
.......................................................                  [100%]
127 passed in 0.22s
```

```text
$ uv run pytest -q
........................................................................ [ 11%]
........................................................................ [ 22%]
........................................................................ [ 33%]
........................................................................ [ 45%]
........................................................................ [ 56%]
........................................................................ [ 67%]
........................................................................ [ 79%]
........................................................................ [ 90%]
.............................................................            [100%]
637 passed, 1 deselected in 12.44s
```

```text
$ uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85
============================= test session starts ==============================
platform darwin -- Python 3.14.6, pytest-9.2.0, pluggy-1.7.0
rootdir: <repository>
configfile: pyproject.toml
testpaths: tests
plugins: cov-7.1.0, platformdirs-4.14.4, hypothesis-6.170.14, anyio-4.16.0, asyncio-1.4.1.post1
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collected 638 items / 1 deselected / 637 selected

tests/execution/test_pg.py ............................................. [  7%]
............                                                             [  8%]
tests/execution/test_unit.py ........................................... [ 15%]
......................                                                   [ 19%]
tests/gate/test_boundaries.py .......................................... [ 25%]
..........................                                               [ 29%]
tests/gate/test_fuzz.py ......                                           [ 30%]
tests/gate/test_policy.py .......................                        [ 34%]
tests/gate/test_sqlglot_contract.py .                                    [ 34%]
tests/gate/test_valid.py ............................................... [ 41%]
.                                                                        [ 42%]
tests/generation/test_step6.py ........................................  [ 48%]
tests/integration/test_catalog_pg.py ...............                     [ 50%]
tests/integration/test_enterprise.py ...                                 [ 51%]
tests/integration/test_gate_pg.py ...................................... [ 57%]
..........                                                               [ 58%]
tests/integration/test_health.py .                                       [ 58%]
tests/integration/test_pruning_pg.py ......                              [ 59%]
tests/retry/test_pg.py ...........                                       [ 61%]
tests/retry/test_unit.py ............................................... [ 68%]
.....................                                                    [ 72%]
tests/security/test_catalog_permissions.py .............                 [ 74%]
tests/security/test_gate_rejections.py ................................. [ 79%]
....................................................................     [ 90%]
tests/security/test_roles.py .............                               [ 92%]
tests/unit/test_catalog_models.py ....................                   [ 95%]
tests/unit/test_config.py ..........                                     [ 96%]
tests/unit/test_dataset.py ......                                        [ 97%]
tests/unit/test_health_errors.py ...                                     [ 98%]
tests/unit/test_logging.py ..                                            [ 98%]
tests/unit/test_pruning_algorithms.py .....                              [ 99%]
tests/unit/test_pruning_evaluation.py ....                               [100%]

================================ tests coverage ================================
_______________ coverage: platform darwin, python 3.14.6-final-0 _______________

Name                                    Stmts   Miss Branch BrPart  Cover   Missing
-----------------------------------------------------------------------------------
src/text2sql/__init__.py                    0      0      0      0   100%
src/text2sql/api/__init__.py                0      0      0      0   100%
src/text2sql/api/app.py                    30      0      0      0   100%
src/text2sql/catalog/__init__.py            0      0      0      0   100%
src/text2sql/catalog/descriptions.py       51      1     16      1    97%   41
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
src/text2sql/generation/__init__.py         2      0      0      0   100%
src/text2sql/generation/generator.py       11      0      0      0   100%
src/text2sql/generation/models.py          13      0      0      0   100%
src/text2sql/generation/prompt.py          17      0      0      0   100%
src/text2sql/generation/response.py        20      0      8      0   100%
src/text2sql/llm/__init__.py                2      0      0      0   100%
src/text2sql/llm/client.py                 18      0      0      0   100%
src/text2sql/llm/fake.py                   11      0      2      0   100%
src/text2sql/llm/ollama.py                 61      2     16      3    94%   25, 73->75, 99
src/text2sql/logging.py                    15      0      0      0   100%
src/text2sql/pruning/__init__.py            0      0      0      0   100%
src/text2sql/pruning/columns.py            33      0     18      1    98%   26->24
src/text2sql/pruning/context.py            19      0      4      0   100%
src/text2sql/pruning/evaluation.py         96     15     26      3    85%   76, 181-232, 259
src/text2sql/pruning/graph.py              71      0     34      2    98%   27->25, 103->101
src/text2sql/pruning/metrics.py            30      0      8      0   100%
src/text2sql/pruning/models.py             39      0      2      0   100%
src/text2sql/pruning/retrieval.py          65      2     18      2    95%   67, 105
src/text2sql/retry/__init__.py              3      0      0      0   100%
src/text2sql/retry/models.py              103      3     28      3    95%   67, 94, 97
src/text2sql/retry/orchestrator.py         62      0     20      1    99%   51->120
src/text2sql/retry/policy.py               38      0     26      0   100%
src/text2sql/retry/prompt.py               15      0      2      0   100%
src/text2sql/seed/__init__.py               0      0      0      0   100%
src/text2sql/seed/dataset.py               68      0     26      0   100%
src/text2sql/seed/load.py                 100     15     48     10    83%   38, 42, 47, 49, 51, 64, 73, 82, 206, 218-224, 230
-----------------------------------------------------------------------------------
TOTAL                                    2032     54    672     43    96%
Required test coverage of 85% reached. Total coverage: 96.41%
====================== 637 passed, 1 deselected in 12.80s ======================
```

```text
$ uv run python .cache/step4/health.py
GET /health
HTTP 200
{"status":"healthy"}

```

```text
Prior staged files outside intended docs/Makefile preserved byte-for-byte: 54
While-loop AST nodes in retry: 0
.env tracked: False
TODO/FIXME: False
Hardcoded database port: False
Database driver import: False
Executor private access: False
Full schema fallback: False
Pruning call: False
Query endpoint: False
Production executor call sites: 1
Loop bound: for index in range(self._config.max_retries + 1)
LLM/provider/generation source unchanged from approved staged baseline
```
