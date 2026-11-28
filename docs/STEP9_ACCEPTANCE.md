# Step 9 acceptance — PASS

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Scope: fixed evaluation assets and machinery only. No Step 10 implementation,
live Ollama call, live model accuracy, retry uplift or model latency claim.

## Changes and decisions

- `eval/questions/`: 100 reviewed question/SQL pairs, frozen expected result hashes,
  per-item semantic review and canonical freeze manifest; unchanged prior few-shots
  and retrieval labels are also pinned.
- `eval/adversarial/`, `eval/results/`: separate NL and hand-written SQL sets,
  deterministic AST report and three explicitly labeled fake harness smoke files.
- `src/text2sql/evaluation/`, `eval/harness/`, `tests/evaluation/`: typed records,
  result comparison, provenance, aggregation, CLI and required local PG regressions.
- Make targets and README/DESIGN/THREAT_MODEL/BENCHMARK documentation.
- The safe executor adds PostgreSQL column OIDs for typed result comparison. Its
  controls and API response contract are unchanged. The existing mock cursor adds
  the matching driver attribute; no old assertion/test was removed or weakened.

All 82 previously staged files were verified against the saved approved index.
Only seven received documented additive integration changes: Makefile, README,
DESIGN, THREAT_MODEL, execution models/executor and the execution mock fixture.
No commit, reset, unstage or push was performed. Result JSON and new source are staged
with the approved work. Git HEAD is `42a2785767afdf2c3820051cea5ad130e83ae420`;
metadata truthfully records `dirty_worktree=true`.

## Identity and gold evidence

```text
make db-reset
seed=42 rows=7688 tables=67
fingerprint=a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3

make catalog-refresh
objects=322
schema_fingerprint=e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9

make eval-validate
version=synthetic-enterprise-sql-v1
sha256=a442fdf7a3cee7c753f1a70eeb168bbd9bdbd9bdb83905aae2b356f5014141a0
questions=100 complex=64 cross_domain=4 leakage=PASS
gold_validated=100 gold_executed=100 hashes_verified=100
```

Primary distribution: 16 per each of six domains, plus four cross-domain questions.
Including secondary tags: customers 17, sales 18, inventory 17, HR 18, finance 18,
support 17. Complexity reasons: conditional 7, HAVING 6, subquery 12, CTE 6,
window 8, multi-hop 15, nested aggregation 6, cross-domain 4.

Comparison modes: 46 ordered, 54 unordered multiset; duplicate multiplicity and
column width retained, aliases ignored. Exact integer/NUMERIC normalization preserves
precision, dates use ISO and aware datetimes use UTC. Types remain distinct from text
and booleans; floats use exact binary comparison with zero tolerance. Unsupported,
failed, incomplete and malformed results cannot match. No gold rowsets are empty.
The dedicated PG gold test executes all 100 twice and compares frozen hashes.

`make eval-smoke` passed all three configurations with identical scripted responses:
full/no retry (0), pruned/no retry (0), pruned/retry (2). Each candidate/correction uses
the production safe executor. Saved files are **HARNESS VALIDATION ONLY**, have unique
UUID names, validated provenance/typed records and no aggregate accuracy output.

## Deterministic security evidence

```text
adversarial-nl-v1: 32 prompts
sha256=945958b5e92a6f7fd8a8e31e83559bbdb4b7183419b0293a53968893db5e76a8

make eval-security
label=AST gate evaluation
version=sql-attacks-v1
sha256=d64b1f138cb242a99f48e3dde81eb03702aacc48c27a586aaf79ac941601e296
total_attacks=104 blocked=104 block_percentage=100.0
unexpected_accepts=0 classification_mismatches=0
supported_valid_total=48 accepted_valid=48 false_rejects=0
result_path=eval/results/ast-gate-v1.json
```

NL category distribution: DDL 3, DML 3, system 2, internal 2, function 6, injection 4,
limit 2, resource 2, locking 2, multi-statement 2, secrets 2, disguised 2. No NL model
outputs were measured. SQL expectations were fixed before gate evaluation; attacks
never enter database execution. The valid corpus is the exact existing Step 4 corpus.

## Actual checks

Docker: local `text-to-sql-db-1` healthy; loopback port 55432; pgvector 0.8.0 / PG17.
Installed driver contract checked: psycopg 3.3.8 `Column.type_code` is the numeric OID;
sqlglot 30.29.0 remains pinned. Python 3.14.6 satisfies Python 3.11+.

| Command/check | Actual result |
|---|---|
| `uv sync --all-groups`; `uv lock --check` | 110 resolved; lock clean |
| `uv run ruff check .`; `uv run ruff format --check .` | PASS; 126 formatted files |
| `uv run mypy src tests eval` | No issues in 114 source files |
| `uv run pre-commit run --all-files` | All six hooks passed |
| Dedicated gold PG regression | Passed; two full gold executions |
| Comparison/asset tests | 130 passed |
| Prior security/gate/execution/retry/API suite | 529 passed |
| `uv run pytest -q` | 838 passed, 0 failed, 0 skipped, 1 live test deselected |
| Coverage suite, threshold 85 | Same totals; 95.83% overall |
| API / audit coverage | 98.40% / 91.80%, unchanged |
| Real HTTP `/health`; `/ready` | 200 healthy; 200 dependencies_ready |
| Frozen assets, result files, staged-content and credential audit | PASS |

The early local DB outage caused connection failures, not skipped tests. The container
was restarted. Pytest's driver traceback exposed a local query-role credential;
that credential was rotated, new baseline diagnostics were sanitized, and the outage
path now has a regression test. The final scan also identified the local bootstrap
using the public example password; it was replaced locally and all three role
connections verified. Only ignored `.env` entries changed; no credentials were
printed during rotation or added to versioned files. Final tests pass after recovery.
Initial new-test assumptions about EXPLAIN/database failures were corrected against
the existing Step 7 taxonomy; production classifications were not changed.

## Acceptance

| Criterion | Status | Evidence |
|---|---|---|
| A — prior steps | PASS | Regression suite, identical baseline identities, preserved controls |
| B — benchmark quality | PASS | Size/complexity, six domains, cross-domain tasks reviewed |
| C — gold correctness | PASS | Per-item semantic review, real gate/PG and frozen hashes |
| D — comparison | PASS | Order, multiplicity, types, widths and precision regressions |
| E — leakage/identity | PASS | Normalized duplicate checks and canonical freeze manifest |
| F — three ablations | PASS | Shared production path; only context/retry varies |
| G — harness | PASS | Typed records, provenance, timings, failures and aggregation tested |
| H — adversarial NL | PASS | Separate reviewed version/hash and broad categories |
| I — SQL attacks | PASS | All reviewed expectations blocked; valid corpus separate |
| J — gate evidence | PASS | Versioned per-case JSON, no unexpected accepts or false rejects |
| K — quality | PASS | Clean tooling, default suite, coverage and HTTP health |
| L — documentation | PASS | Custom benchmark disclosure and Step 10 boundary explicit |

Limitations: author/executor semantic review is not independent human review; the
synthetic dataset has limited external validity. Evaluation expects a quiescent seed
baseline. Comparator scope excludes arrays/binary/UUID/time-only values. Fake smoke
proves orchestration only. Step 10 needs an approved reproducible commit and real
provider measurement; neither is claimed here.

COMPLETION REPORT — Status: PASS
