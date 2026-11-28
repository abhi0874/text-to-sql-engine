# Step 6 acceptance — PASS

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Verified 2026-11-06 on Python 3.14.6. Only Step 6 was implemented; the approved
staged Step 4/5 work remains preserved. No commit or push was performed.

## Implementation

Created llm/{__init__,client,fake,ollama}.py; generation/{__init__,models,prompt,
response,generator}.py and examples-v1.json; tests/generation/test_step6.py and
 tests/live/test_ollama.py. Updated catalog/descriptions.py, pyproject.toml,
uv.lock, .env.example, Makefile, README.md, DESIGN.md and THREAT_MODEL.md.

One provider-neutral LLMClient Protocol provides immutable typed requests and
responses. The existing catalog fixture client implements it with a concrete
string-call compatibility overload. FakeClient consumes explicit ordered strings,
records request history, and raises on missing fixtures without fallback.

Ollama uses HTTPX with loopback-only HTTP configuration, no inherited proxies,
no redirects/retries, connect timeout 3 seconds and read timeout 60 seconds.
Model configuration comes from OLLAMA_MODEL only. Defaults temperature 0 and seed
42 are supported by the official [Ollama compatibility API](https://docs.ollama.com/api/openai-compatibility).
No provider construction or network request occurs on import.

Prompt sql-generation-v1 includes six examples-v1 fixtures. Static instructions
and examples are a system message; JSON question/schema fields are a user message.
Only the supplied typed PrunedSchema.context is used. Sorted compact UTF-8 JSON
of the complete Request (messages and parameters) is hashed with SHA-256.

Generation makes one completion call and returns untrusted candidate_sql,
raw_response, provider/model/parameter provenance and prompt version/hash.
Extraction accepts raw SQL or one complete SQL/generic fence, rejects blank,
prose, bare expressions and multiple statements, and never certifies safety.
There is no generation-side database access, execution, re-pruning or retry.
Step 5 remains the execution facade and invokes the Step 4 gate.

## Results

- Required default suite: 558 passed, 0 failed, 0 skipped.
- Optional live tests: 1 intentionally deselected by default marker configuration.
- Full production statement/branch coverage: 96.26%; threshold 85%.
- llm: 105/110 covered statements plus branches = 95.45%.
- generation: 71/71 covered statements plus branches = 100.00%.
- Six few shots: six gate passes and six successful safe executions.
- One fake-generated candidate separately executed successfully through Step 5.
- Real HTTP /health returned 200 with {"status":"healthy"}.

The fake-path proof replaces socket construction and Ollama construction with
failing test doubles. A separate fresh-interpreter audit-hook test rejects any
socket event during import and forbids HTTP client construction. This proves the
tested construction/injection paths; no packet-level capture is claimed.

Live Ollama smoke not required for Step 6 acceptance; OLLAMA_MODEL is not configured.
No model was guessed, discovered, selected or downloaded. The explicit
make live-llm-smoke command is sequential and excluded from make test/check/hooks.

## Acceptance criteria

| Criterion | Result | Evidence |
|---|---|---|
| A Previous steps | PASS | Full suite, unchanged seed/catalog fingerprints, health 200; Step 3 data untouched |
| B Shared abstraction | PASS | Exactly one LLMClient Protocol; catalog adapter and regressions |
| C Fake provider | PASS | Ordered replay, history, exhaustion and provenance tests |
| D Ollama provider | PASS | Loopback/configuration and mocked transport tests; official API verified |
| E Default isolation | PASS | Fake/socket/import proofs; live marker excluded |
| F Prompt | PASS | Version/hash contract, typed pruned input and JSON delimiters tested |
| G Few shots | PASS | All six pass gate and executor |
| H Extraction | PASS | Raw/fenced SQL accepted; malformed/ambiguous/prose rejected |
| I Pipeline | PASS | One call, typed result; no execution, re-pruning or retry |
| J Security integration | PASS | Fake candidate uses existing safe facade; no permission changes |
| K Quality | PASS | Lint/format/types/hooks; 558 required tests; coverage 96.26% |
| L Documentation | PASS | README/DESIGN/THREAT_MODEL updated; no model accuracy claim |

## Known limits and deviations

No live model response or model quality was evaluated. Local transport restriction
assumes trusted local Ollama configuration and locally installed models. Prompt
instructions do not guarantee injection resistance or semantic correctness; the
deterministic gate and database role remain mandatory. Seeds do not promise
bitwise model determinism. LLM and generation tests are consolidated in one module
rather than separate test directories. No Step 7+ implementation was added.

## Actual command output

The following outputs are from the final acceptance run. Local PostgreSQL was used;
LLM transport tests used MockTransport and catalog refresh used fake embeddings.

```text
$ docker compose up -d --wait db
 Container text-to-sql-db-1 Running
 Container text-to-sql-db-1 Waiting
 Container text-to-sql-db-1 Healthy
```

```text
$ docker compose ps
NAME               IMAGE                          COMMAND                  SERVICE   CREATED        STATUS                   PORTS
text-to-sql-db-1   pgvector/pgvector:0.8.0-pg17   "docker-entrypoint.s…"   db        45 hours ago   Up 3 minutes (healthy)   127.0.0.1:55432->5432/tcp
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
87 files already formatted
```

```text
$ uv run mypy src tests
Success: no issues found in 80 source files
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
$ uv run pytest tests/gate tests/security tests/execution -q
........................................................................ [ 18%]
........................................................................ [ 36%]
........................................................................ [ 54%]
........................................................................ [ 72%]
........................................................................ [ 91%]
...................................                                      [100%]
395 passed in 1.21s
```

```text
$ uv run pytest tests/generation -q -s
{"question":"Customer IDs","candidate_sql":"SELECT id FROM business.customers","raw_response":"SELECT id FROM business.customers","completion":{"text":"SELECT id FROM business.customers","provider":"fake","model":"scripted-fixture","temperature":0.0,"seed":42},"prompt_version":"sql-generation-v1","prompt_sha256":"9572adab63293a2f68083db082779917bf16ff95343b013351f8306eb827912a"}
.......................................Few shots: total=6 gate accepted=6 execution successful=6; fake candidate executed separately
.
40 passed in 0.35s
```

```text
$ uv run pytest tests/generation/test_step6.py::test_fake_prompt_isolation -q -s
{"question":"Customer IDs","candidate_sql":"SELECT id FROM business.customers","raw_response":"SELECT id FROM business.customers","completion":{"text":"SELECT id FROM business.customers","provider":"fake","model":"scripted-fixture","temperature":0.0,"seed":42},"prompt_version":"sql-generation-v1","prompt_sha256":"9572adab63293a2f68083db082779917bf16ff95343b013351f8306eb827912a"}
.
1 passed in 0.07s
```

```text
$ uv run pytest tests/security -q
........................................................................ [ 56%]
.......................................................                  [100%]
127 passed in 0.21s
```

```text
$ uv run pytest -q
........................................................................ [ 12%]
........................................................................ [ 25%]
........................................................................ [ 38%]
........................................................................ [ 51%]
........................................................................ [ 64%]
........................................................................ [ 77%]
........................................................................ [ 90%]
......................................................                   [100%]
558 passed, 1 deselected in 12.06s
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
collected 559 items / 1 deselected / 558 selected

tests/execution/test_pg.py ............................................. [  8%]
............                                                             [ 10%]
tests/execution/test_unit.py ........................................... [ 17%]
......................                                                   [ 21%]
tests/gate/test_boundaries.py .......................................... [ 29%]
..........................                                               [ 34%]
tests/gate/test_fuzz.py ......                                           [ 35%]
tests/gate/test_policy.py .......................                        [ 39%]
tests/gate/test_sqlglot_contract.py .                                    [ 39%]
tests/gate/test_valid.py ............................................... [ 47%]
.                                                                        [ 48%]
tests/generation/test_step6.py ........................................  [ 55%]
tests/integration/test_catalog_pg.py ...............                     [ 57%]
tests/integration/test_enterprise.py ...                                 [ 58%]
tests/integration/test_gate_pg.py ...................................... [ 65%]
..........                                                               [ 67%]
tests/integration/test_health.py .                                       [ 67%]
tests/integration/test_pruning_pg.py ......                              [ 68%]
tests/security/test_catalog_permissions.py .............                 [ 70%]
tests/security/test_gate_rejections.py ................................. [ 76%]
....................................................................     [ 88%]
tests/security/test_roles.py .............                               [ 91%]
tests/unit/test_catalog_models.py ....................                   [ 94%]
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
src/text2sql/seed/__init__.py               0      0      0      0   100%
src/text2sql/seed/dataset.py               68      0     26      0   100%
src/text2sql/seed/load.py                 100     15     48     10    83%   38, 42, 47, 49, 51, 64, 73, 82, 206, 218-224, 230
-----------------------------------------------------------------------------------
TOTAL                                    1811     51    596     39    96%
Required test coverage of 85% reached. Total coverage: 96.26%
====================== 558 passed, 1 deselected in 12.45s ======================
```

```text
$ uv run python .cache/step4/health.py
GET /health
HTTP 200
{"status":"healthy"}

```

```text
============================= test session starts ==============================
platform darwin -- Python 3.14.6, pytest-9.2.0, pluggy-1.7.0 -- <repository>/.venv/bin/python3
cachedir: .pytest_cache
hypothesis profile 'gate-default' -> max_examples=50, deadline=timedelta(milliseconds=500)
rootdir: <repository>
configfile: pyproject.toml
plugins: cov-7.1.0, platformdirs-4.14.4, hypothesis-6.170.14, anyio-4.16.0, asyncio-1.4.1.post1
asyncio: mode=Mode.STRICT, debug=False, asyncio_default_fixture_loop_scope=function, asyncio_default_test_loop_scope=function
collecting ... collected 40 items / 18 deselected / 22 selected

tests/generation/test_step6.py::test_scripted_order_and_provenance PASSED [  4%]
tests/generation/test_step6.py::test_import_without_network_or_model PASSED [  9%]
tests/generation/test_step6.py::test_loopback[http://127.0.0.1:11434/v1] PASSED [ 13%]
tests/generation/test_step6.py::test_loopback[http://localhost:11434/v1] PASSED [ 18%]
tests/generation/test_step6.py::test_loopback[http://[::1]:11434/v1] PASSED [ 22%]
tests/generation/test_step6.py::test_remote_rejected[https://example.com:443/v1] PASSED [ 27%]
tests/generation/test_step6.py::test_remote_rejected[http://127.0.0.1.evil:11434/v1] PASSED [ 31%]
tests/generation/test_step6.py::test_remote_rejected[http://user:password@localhost:11434/v1] PASSED [ 36%]
tests/generation/test_step6.py::test_remote_rejected[http://localhost:11434/v1?x=1] PASSED [ 40%]
tests/generation/test_step6.py::test_remote_rejected[bad] PASSED         [ 45%]
tests/generation/test_step6.py::test_remote_rejected[http://[::2]:11434/v1] PASSED [ 50%]
tests/generation/test_step6.py::test_missing_model PASSED                [ 54%]
tests/generation/test_step6.py::test_transport[valid] PASSED             [ 59%]
tests/generation/test_step6.py::test_transport[http] PASSED              [ 63%]
tests/generation/test_step6.py::test_transport[redirect] PASSED          [ 68%]
tests/generation/test_step6.py::test_transport[timeout] PASSED           [ 72%]
tests/generation/test_step6.py::test_transport[connection] PASSED        [ 77%]
tests/generation/test_step6.py::test_transport[json] PASSED              [ 81%]
tests/generation/test_step6.py::test_transport[missing] PASSED           [ 86%]
tests/generation/test_step6.py::test_transport[empty] PASSED             [ 90%]
tests/generation/test_step6.py::test_transport[length] PASSED            [ 95%]
tests/generation/test_step6.py::test_transport[tools] PASSED             [100%]

====================== 22 passed, 18 deselected in 0.24s =======================
```

## Final audit

.env is ignored and untracked. There is exactly one LLMClient Protocol. No new
provider/generation hardcoded database port, real model tag, automatic model pull,
TODO/FIXME, raw exception logging, provider retry loop, SQL self-correction or
production SQL execution was found. Non-loopback URLs occur only in rejection
fixtures. Step 3 pruning and evaluation/gold data have no staged changes.
The git status includes approved staged Step 4/5 files; they were preserved.
