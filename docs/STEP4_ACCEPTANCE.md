# COMPLETION REPORT — Status: PASS

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Step 4 only: deterministic PostgreSQL AST validation. Approved baseline commits
`834db47` and `42a2785` are preserved. No Step 5 executor, generation provider,
retry loop, query endpoint, audit log, UI, or later benchmark was implemented.

## Outcome

- Full suite: **396 passed, 0 failed, 0 skipped**.
- Full production coverage including branches: **95.72%**, above the required 85%.
- Gate-only coverage calculated from the same run: **96.48%** (795/824 statement
  and branch opportunities). Policy, result taxonomy, join/depth/limit rules, and
  the validator boundary have 100% module coverage in that run.
- Supported-valid real PostgreSQL corpus: **48 total, 48 accepted, 0 rejected**.
  Both original and rewritten queries executed successfully with the query role.
- Focused gate rejection corpus: **101 passing cases**, never executed.
- Security regression: **127 passed**, including the 26 unchanged role/catalog
  permission tests. Pruning regression: **15 passed**.
- Strong fuzz profile: **6 properties × 500 passing examples = 3,000**. No failed
  examples or skipped tests. Strategy-invalid draws are not skipped tests.
- Live API: **GET /health → HTTP 200, {"status":"healthy"}**.
- Ruff, format, strict mypy, lock verification, and all six pre-commit hooks passed.

## Files created or changed

```text
Makefile
README.md
docs/DESIGN.md
docs/STEP4_ACCEPTANCE.md
docs/THREAT_MODEL.md
policies/README.md
policies/gate.schema.json
policies/gate.yaml
pyproject.toml
src/text2sql/gate/__init__.py
src/text2sql/gate/complexity.py
src/text2sql/gate/functions.py
src/text2sql/gate/joins.py
src/text2sql/gate/limit.py
src/text2sql/gate/models.py
src/text2sql/gate/parser.py
src/text2sql/gate/policy.py
src/text2sql/gate/resolver.py
src/text2sql/gate/validator.py
tests/__init__.py
tests/conftest.py
tests/gate/__init__.py
tests/gate/corpus.py
tests/gate/test_boundaries.py
tests/gate/test_fuzz.py
tests/gate/test_policy.py
tests/gate/test_sqlglot_contract.py
tests/gate/test_valid.py
tests/integration/test_gate_pg.py
tests/security/test_gate_rejections.py
uv.lock
```

The existing seed, role permissions, catalog, pruning implementation, API, prior
security tests, benchmark labels, and Step 3 measured results were not changed.

## Gate design

`validate(sql, snapshot, policy)` is an in-memory operation. The caller supplies
a Step 2 immutable catalog snapshot and either an explicit policy path or loaded
policy. No candidate execution, LLM, embedding, query-role connection, or per-name
metadata lookup occurs inside validation.

| Setting | Committed behavior |
| --- | --- |
| Policy | `policies/gate.yaml`; strict model and `gate.schema.json` |
| Allowed schemas | `business` |
| Maximum top-level limit | 100 |
| Maximum total joins | 8, including nested queries and unused CTE bodies |
| Maximum query depth | 8 SELECT/set-operation nodes along an AST path |
| Parser | PostgreSQL dialect, pinned sqlglot 30.29.0, full AST inspection |
| Functions | Reviewed built-ins plus exact/trailing-prefix YAML blocks; qualified calls limited to reviewed `pg_catalog` functions |
| Resolution | Explicit lexical namespaces, snapshot-only base lookup, aliases/CTE outputs/derived outputs/correlation, ambiguity rejection |
| Rewriting | AST-only schema qualification and root LIMIT; serialize/reparse/revalidate fixed point |
| Failure handling | Stable typed rejection for policy, parse, resolution, unsupported, and internal failures |

Installed sqlglot APIs, AST shapes, and scope traversal were inspected and captured
in a contract test. The parser override preserves quoted function identity and
suppresses candidate-containing fallback warnings. Default identifier normalization
does not trust sqlglot metadata comments. PostgreSQL's identifier byte bound is
explicitly enforced. USING outputs merge correctly; direct equality connections
and base-column provenance are required for ON joins.

## Violation taxonomy

| Category | Representative stable codes |
| --- | --- |
| Security | `multiple_statements`, `statement_not_allowed`, `mutation_in_query`, `select_into_not_allowed`, `locking_clause_not_allowed`, `blocked_function`, `schema_not_allowed`, `cartesian_join` |
| Correctness | `parse_error`, `table_not_found`, `column_not_found`, `ambiguous_column`, `invalid_alias_or_scope`, `too_many_joins`, `query_too_deep`, `invalid_limit` |
| Unsupported | `unsupported_from_source`, `unsupported_construct`, `input_too_large` |
| Internal | `invalid_policy`, `internal_validation_error` |

The first failure is returned with a fixed safe message. Raw internal exception
text is never exposed. Original/canonical SQL returned to the caller is deliberately
not logged. The classification is available for a later retry policy; no retry
behavior exists now.

## Actual decision evidence

The following results were produced by the validator using the real 67-table
snapshot. Snapshot fingerprint:
`e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9`.
These proof queries were validated in memory, not executed.

### LIMIT proof

| Original query | Effective limit | Actual returned safe SQL |
| --- | --- | --- |
| `SELECT id FROM business.customers` | 100 | `SELECT id FROM "business".customers LIMIT 100` |
| `SELECT id FROM business.customers LIMIT 10` | 10 | `SELECT id FROM "business".customers LIMIT 10` |
| `SELECT id FROM business.customers LIMIT 1000` | 100 | `SELECT id FROM "business".customers LIMIT 100` |

### Alias, CTE, and correlated scope proof

`alias`: accepted=true, effective_limit=100.

```sql
SELECT c.id FROM "business".customers AS c LIMIT 100
```

`cte`: accepted=true, effective_limit=100.

```sql
WITH x(customer) AS (SELECT id FROM "business".customers) SELECT customer FROM x LIMIT 100
```

`correlated`: accepted=true, effective_limit=100.

```sql
SELECT c.id FROM "business".customers AS c WHERE EXISTS(SELECT 1 FROM "business".orders AS o WHERE o.customer_id = c.id) LIMIT 100
```

### Rejection proof

| Actual case | Violation code |
| --- | --- |
| multiple | `multiple_statements` |
| ddl | `statement_not_allowed` |
| dml | `statement_not_allowed` |
| mutating_cte | `mutation_in_query` |
| select_into | `select_into_not_allowed` |
| blocked_function | `blocked_function` |
| uppercase_function | `blocked_function` |
| qualified_function | `blocked_function` |
| family_function | `blocked_function` |
| system_schema | `schema_not_allowed` |
| unknown_table | `table_not_found` |
| unknown_column | `column_not_found` |
| ambiguous_column | `ambiguous_column` |
| cartesian | `cartesian_join` |
| too_many_joins | `too_many_joins` |
| too_deep | `query_too_deep` |

The ambiguity example was:

```sql
SELECT id FROM business.customers c
JOIN business.orders o ON c.id=o.customer_id
```

It returned `accepted=false`, `ambiguous_column`, and `safe_sql=null`.
Function normalization examples `pg_sleep(1)`, `PG_SLEEP(1)`,
`pg_catalog.pg_sleep(1)`, and `lo_export(1, 'fixture')` each returned
`accepted=false`, `blocked_function`, and `safe_sql=null`.

## Actual mandatory command output (trimmed)

All commands below exited successfully. Environment used repository-local uv and
pre-commit caches, `UV_PYTHON_DOWNLOADS=never`, and explicitly fake/16-dimensional
embeddings for the deterministic catalog path. Docker used the existing local
project socket and its environment-configured port. No credentials or local port
were hardcoded into source/policy/configuration. Raw command logs remain in the
ignored `.cache/step4/` directory.

```text
$ docker compose up -d --wait db
 Container text-to-sql-db-1 Running
 Container text-to-sql-db-1 Waiting
 Container text-to-sql-db-1 Healthy
```

```text
$ docker compose ps
NAME               IMAGE                          COMMAND                  SERVICE   CREATED        STATUS
text-to-sql-db-1   pgvector/pgvector:0.8.0-pg17   "docker-entrypoint.s…"   db        23 hours ago   Up 44 minutes (healthy)
```

```text
$ uv sync --all-groups
Resolved 110 packages in 4ms
Checked 85 packages in 1ms
```

```text
$ uv lock --check
Resolved 110 packages in 4ms
```

```text
$ uv run ruff check .
All checks passed!
```

```text
$ uv run ruff format --check .
63 files already formatted
```

```text
$ uv run mypy src tests
Success: no issues found in 59 source files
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
$ uv run pytest tests/unit/test_pruning_algorithms.py tests/unit/test_pruning_evaluation.py tests/integration/test_pruning_pg.py -q
15 passed in 3.16s
```

```text
$ uv run pytest tests/gate/test_policy.py -q
23 passed in 0.05s
```

```text
$ uv run pytest tests/gate --ignore=tests/gate/test_fuzz.py -q
140 passed in 0.23s
```

```text
$ uv run pytest tests/integration/test_gate_pg.py -q
48 passed in 0.43s
```

```text
$ uv run pytest tests/security/test_gate_rejections.py -q
101 passed in 0.04s
```

```text
$ make gate-fuzz
HYPOTHESIS_PROFILE=gate-acceptance uv run pytest tests/gate/test_fuzz.py -q --hypothesis-show-statistics
......                                                                   [100%]
============================ Hypothesis Statistics =============================
tests/gate/test_fuzz.py::test_statement_formatting:

    - 500 passing, 0 failing, and 0 invalid test cases

  - Stopped because settings.max_examples=500


tests/gate/test_fuzz.py::test_dangerous_function_normalization:

    - 500 passing, 0 failing, and 0 invalid test cases

  - Stopped because settings.max_examples=500


tests/gate/test_fuzz.py::test_scope_aliases:

    - 500 passing, 0 failing, and 43 invalid test cases

  - Stopped because settings.max_examples=500


tests/gate/test_fuzz.py::test_limit_invariant:

    - 500 passing, 0 failing, and 0 invalid test cases

  - Stopped because settings.max_examples=500


tests/gate/test_fuzz.py::test_mutation_ast_invariant:

    - 500 passing, 0 failing, and 24 invalid test cases

  - Stopped because settings.max_examples=500


tests/gate/test_fuzz.py::test_malformed_parser_failures:

    - 500 passing, 0 failing, and 0 invalid test cases

  - Stopped because settings.max_examples=500


6 passed in 1.53s
```

```text
$ uv run pytest tests/security -q
127 passed in 0.24s
```

```text
$ uv run pytest -q
396 passed in 11.35s
```

```text
$ uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85
collected 396 items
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
TOTAL                                    1421     48    520     35    96%
Required test coverage of 85% reached. Total coverage: 95.72%
============================= 396 passed in 11.55s =============================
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

A temporary uvicorn server using the unchanged application performed the live
API check and was stopped afterward:

```text
GET /health
HTTP 200
{"status":"healthy"}
```

The 23 dedicated policy cases include missing/malformed YAML, missing/unknown
fields, boolean/string numeric values, invalid limits, empty/duplicate schemas,
reserved schemas, malformed/duplicate patterns, duplicate keys, YAML aliases,
nested structures, and oversized configuration. All reject with `invalid_policy`.

The stronger Hypothesis profile is `gate-acceptance`, with `max_examples=500`
and `deadline=500` ms per example; no health checks are suppressed. Its six families
cover statement/comment/casing separation, dangerous function normalization,
unknown/ambiguous references under alias changes, LIMIT rewrite invariants,
constructed mutation ASTs, and malformed parser inputs. Ordinary tests use 50
examples per property. This is regression evidence, not a latency measurement or
an adversarial benchmark score.

## Acceptance criteria A–L

| Criterion | Status | Evidence |
| --- | --- | --- |
| A — Previous steps | PASS | All 101 earlier tests preserved within 396-pass suite; 67 tables / 7,688 rows and approved fingerprint; refresh/pruning/security/health pass |
| B — Parsing/query shape | PASS | Parser contract; one statement; DDL/DML/commands/mutating CTE/INTO/lock rejections |
| C — Function/schema safety | PASS | YAML blocks plus reviewed functions; qualified/cased/quoted variants; all non-approved schemas reject |
| D — Resolution | PASS | Alias/CTE/derived/correlated/quoted/USING/wildcard tests, exact catalog lookup, ambiguity rejection |
| E — Join guardrails | PASS | Constrained joins and USING pass; CROSS/comma/NATURAL/constant/one-sided joins reject; total join budget enforced |
| F — Complexity/LIMIT | PASS | At-limit and over-limit depth/join tests; literal/dynamic/FETCH/OFFSET tests; actual LIMIT proofs; final reparse fixed point |
| G — Fail closed | PASS | 23 policy tests; parser/resolver/rewrite/version failure injection; sanitized typed rejection |
| H — Typed results | PASS | Frozen Pydantic result/violation models, stable codes/categories, safe SQL only upon acceptance |
| I — Fuzzing | PASS | Six properties each reach 500 passing examples; zero failing examples or skipped tests |
| J — Real integration | PASS | Real 67-table snapshot; 48/48 supported-valid original and rewritten queries execute; rejected corpus never executes |
| K — Quality | PASS | Ruff/format/mypy/pre-commit clean; 396 passed, 0 failed, 0 skipped; 95.72% production coverage |
| L — Documentation | PASS | README, DESIGN, THREAT_MODEL, policy documentation/schema, and this measured report; unsupported forms and future execution stated |

## Final audit and limitations

`git diff --check` passed. Review found no staged secrets or `.env`, hardcoded local
port, Step 5 execution implementation, candidate/exception logging, SQL statement
splitting, regex-only SQL parsing, TODO/FIXME, skipped security/fuzz tests, or
weakened database permissions. Gate `.split()` calls only construct static node/name
sets; the policy regex validates pattern syntax, never SQL. Candidate execution
appears only in the fixed supported-valid PostgreSQL integration test. The gate's
no-I/O/architecture test independently blocks connection/socket/file access when
policy and snapshot are preloaded.

No outstanding failing checks are known. Deliberate limitations remain:

- Recursive/LATERAL/NATURAL/CROSS/comma, function/VALUES sources, DISTINCT ON,
  grouping sets, named windows, custom types/functions/operators, dynamic bounds,
  WITH TIES, and inequality/expression-only joins are unsupported.
- Derived/CTE expression outputs need explicit aliases or a column-name list;
  unquoted non-ASCII and overlength identifiers reject. These are documented
  restrictions on valid PostgreSQL, not claims those features are inherently unsafe.
- Validation does not fully type-check PostgreSQL, prove selectivity, bound scan or
  scalar-value size, or eliminate schema-drift/server-overload assumptions. Trusted
  catalog and server definitions remain necessary. The query role is an independent
  defense; future controlled execution must enforce transaction, timeout, cost,
  search_path, and row-fetch bounds.
- Tests use disposable local fixtures. After testing, the catalog was refreshed
  with the deterministic fake provider at dimension 16 (322 objects), without
  loading/downloading the real model. The committed Step 3 real-model results and
  measured retrieval limitations remain unchanged.
- Automatic approval review initially hit an account usage limit before staging;
  after the user's continuation, staging and all required hooks completed.

Step 5 remains unimplemented.

## Final repository status

All listed changes are staged for review; no commit or push was created.

```text
$ git status --short
M  Makefile
M  README.md
M  docs/DESIGN.md
A  docs/STEP4_ACCEPTANCE.md
A  docs/THREAT_MODEL.md
A  policies/README.md
A  policies/gate.schema.json
A  policies/gate.yaml
M  pyproject.toml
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
