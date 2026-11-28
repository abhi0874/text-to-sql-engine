# Step 10 preparation evidence

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

**Status: INCOMPLETE — READY FOR HUMAN LIVE RUN.** Preparation passed; Step 10 itself
is not approved. Proceed to Step 11: **NO**.

## Delivered

Human-started sequential CLI for the exact nine benchmark and three adversarial runs;
real-embedding/catalog and compatibility preflight; revision/tree/model provenance;
immutable atomic result publication; validated resume; complete typed observations;
offline aggregation and deterministic Markdown/JSON report generation. No primary
ablation, benchmark item, gold result, complexity label, comparison mode, adversarial
label, few-shot or pruning budget changed.

The existing harness now records domains and provider usage and supports frozen NL
prompts without inventing gold answers. Seed omission is explicit and recorded only
following a specific unsupported-seed response. The existing Ollama provider retains
loopback-only transport and now retains valid usage counters and rejects a response
identifying a different model. The gate, safe executor, role and API controls remain
unchanged. Six existing integration files changed; prior approved work was preserved.
No automatic commit or push occurred.

Exact setup, safety-regression/catalog ordering, 12 sequential commands, resume and
report commands are in [STEP10_RUNBOOK.md](STEP10_RUNBOOK.md). The printed CLI matrix
was checked against that document.

## Frozen identities verified

```text
benchmark: synthetic-enterprise-sql-v1; questions=100; complex=64
benchmark SHA-256:
a442fdf7a3cee7c753f1a70eeb168bbd9bdbd9bdb83905aae2b356f5014141a0
dataset fingerprint:
a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3
schema fingerprint:
e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9
adversarial NL SHA-256 (32):
945958b5e92a6f7fd8a8e31e83559bbdb4b7183419b0293a53968893db5e76a8
SQL attack SHA-256 (104):
d64b1f138cb242a99f48e3dde81eb03702aacc48c27a586aaf79ac941601e296
```

`make eval-validate`: all 100 gold SQL queries validated, executed and matched frozen
hashes. Exact leakage and all freeze-manifest checks passed. Actual dataset/schema
fingerprints match; Docker PostgreSQL is healthy.

## Live configuration and blockers

- Git HEAD: `42a2785767afdf2c3820051cea5ad130e83ae420`; dirty/staged tree. A clean
  approved fixed revision is preferred; deliberate dirty runs require `--allow-dirty`
  at preflight and record a deterministic tree identity in every completed artifact.
- `OLLAMA_MODEL`: **missing**. No tag was guessed, selected or pulled.
- Read-only loopback `/api/version` probe: server **0.40.14**, reachable. An earlier
  unprivileged CLI probe was blocked by the sandbox; the permitted HTTP probe resolved
  that ambiguity. No generation call was made.
- Temperature: prepared at 0. Seed: prepared at 42; installed-server parameter
  acceptance remains **pending** the human-started compatibility probe. Unsupported
  seed handling was tested with recorded responses, not claimed as live evidence.
- Prompt: `sql-generation-v1`; correction: `sql-correction-v1`; few-shots: `examples-v1`.
- Embedding model/revision: `sentence-transformers/all-MiniLM-L6-v2` /
  `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, dimension 384. The approved snapshot,
  config and weight files exist in the repository cache. Real catalog preparation
  is an explicit human command; final offline tests left a fake development catalog.

OLLAMA_MODEL is required for the live Step 10 run.
Set it to the exact desired tag shown by `ollama list`.

FINAL LIVE EVALUATION REQUIRES A FIXED REVISION.

## Actual preparation checks

| Check | Evidence |
|---|---|
| uv sync / lock | 110 resolved; lock check passed |
| Ruff / formatting / strict mypy | Passed; mypy checked `src tests eval` |
| Pre-commit | All six hooks passed |
| Aggregation, integrity, runtime and real-PG fake-provider tests | 56 passed |
| Full default suite | **894 passed, 0 failed, 0 skipped, 1 optional live test deselected** |
| Coverage suite | Same totals; **93.55%**, required threshold 85% |
| Real HTTP health / readiness | Both HTTP 200 |
| Frozen SQL gate regression | **104 blocked; 0 unexpected accepts; 0 classification mismatches** |
| Supported-valid regression | **48 accepted; 0 false rejects** |
| Artifact and credential audit | Frozen files preserved; `.env` ignored; no credentials in tracked files |

The new dedicated PG tests initially assumed an existing catalog and failed after
security regressions reset it. Their own module fixture now creates fake catalog
vectors explicitly; standalone and full suites pass. No test was skipped, weakened
or removed, and production retrieval failure behavior remains visible.

Tests cover exact percentile arithmetic, negative pruning effects, repeat aggregates,
complete matrix/provenance checks, corrupt or missing questions, unsafe/inconsistent
boundaries, token types, overlapping timestamps, atomic no-overwrite publication,
partial-run restart, sequential locking, dirty-tree refusal, unsupported seed,
parameter propagation and all 32 NL prompts through the real safe executor using
scripted providers. Synthetic unit-test arithmetic is not model-quality evidence.

## Live evidence still absent

Completed benchmark files: **0 / 9**. Completed adversarial files: **0 / 3**.
No real accuracy, complex accuracy, pruning effect, retry uplift, model failure
breakdown, live latency percentile, live token total or live adversarial safe-outcome
rate is available. No final `docs/EVALUATION.md` or aggregate live report was fabricated.
The generator refuses to produce those documents until the complete matrix validates.

| Acceptance | Current status | Evidence or remaining gate |
|---|---|---|
| A — frozen inputs | PASS | All identities and gold verification unchanged |
| B — reproducibility | PENDING | Recording implemented; exact model and final revision required |
| C — run matrix | PENDING | Sequential commands ready; no live run files |
| D — fair ablations | PENDING | Shared path/configuration tested; live consistency still required |
| E — accuracy | PENDING | Aggregator tested; actual repeat results absent |
| F — pruning/retry analysis | PENDING | Calculations tested; real effects absent |
| G — failures | PENDING | Retention/classification implemented; live breakdown absent |
| H — adversarial NL | PENDING | Frozen set and safe pipeline tested; three live repeats absent |
| I — gate regression | PASS | All attack/valid expectations met on preparation tree |
| J — latency | PENDING | Monotonic timing and percentiles ready; real measurements absent |
| K — result integrity | PENDING | Validation/atomicity/resume tests pass; final artifacts absent |
| L — evaluation report | PENDING | Deterministic generator ready; final report appropriately absent |
| M — quality | PASS | Required offline tooling, suite and coverage passed |

Limits affecting interpretation: this remains a custom synthetic benchmark with
executor-authored/reviewed gold, not independent human review or a leaderboard.
Gold-table presence is diagnostic, not proof of the only correct query. Safety
counts describe the implemented gate classification and observed execution boundary,
not unknown vulnerabilities. The lock cannot control another Ollama project. Runtime
context defaults, local hardware, reloads and competing workloads can affect results.
Three repeats do not establish statistical significance. Dirty results must disclose
their actual tree identity, not only HEAD. Any gold defect discovered live requires
stopping and gatekeeper review. No Step 11 work is included.

COMPLETION REPORT — Status: INCOMPLETE — READY FOR HUMAN LIVE RUN
