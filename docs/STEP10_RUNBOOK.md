# Step 10 — human-started local evaluation

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Historical collection runbook. The approved run has completed; its frozen results
and exact measured source identity are in [EVALUATION.md](EVALUATION.md). These
commands are for a separately authorized new collection, not installation/demo.
Never rerun or overwrite completed official artifacts.

## Prerequisites and revision

Use the repository root and the existing ignored `.env`. Only the exact desired
`OLLAMA_MODEL` tag must be supplied. Never automatically pick a listed model or pull
one. The installed Ollama **server** must be running; start `ollama serve` in another
terminal if necessary, and keep the other Ollama project idle during measurement.
The repository lock serializes this project's live processes, not other applications.

```sh
# Run from your repository checkout root.
export UV_CACHE_DIR="$PWD/.cache/uv"
export PRE_COMMIT_HOME="$PWD/.cache/pre-commit"
export UV_PYTHON_DOWNLOADS=never
export HF_HOME="$PWD/.cache/huggingface"
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
ollama list
read -r OLLAMA_MODEL </dev/tty
export OLLAMA_MODEL

git rev-parse HEAD
git status --porcelain
make eval-live-inspect
```

After `read`, enter the exact tag displayed by `ollama list`. `OLLAMA_MODEL` can
instead be explicitly configured in `.env`. No tag is built into evaluation code.

**FINAL LIVE EVALUATION REQUIRES A FIXED REVISION.** Review and commit the approved
staged preparation yourself before the commands below. The agent does not commit or
push automatically. If you deliberately elect to measure the staged tree, replace
the preflight command with the documented `--allow-dirty` variant. Every file then
records HEAD, `dirty_worktree=true`, explicit dirty authorization and a deterministic
content/mode/symlink identity of tracked and nonignored untracked files. Such results
must not be attributed solely to HEAD. Clean fixed code is preferred for public claims.

Frozen benchmark: `synthetic-enterprise-sql-v1`, 100 questions, 64 complex, SHA-256
`a442fdf7a3cee7c753f1a70eeb168bbd9bdbd9bdb83905aae2b356f5014141a0`.
Gold SQL, expected results, modes, labels, few-shots and pruning settings remain frozen.
Any genuine gold defect requires stopping and gatekeeper review, not editing a query
and continuing measurement.

## Preflight order

The existing Step 5 regression tests reset the local project database and clear the
catalog. Therefore run them **before** explicitly refreshing real embeddings. This
ordering avoids mixing fake vectors or unnecessarily regenerating descriptions after
catalog preparation. Do not run default tests or `db-reset` while collecting results.

```sh
docker compose up -d --wait db
docker compose ps
make eval-live-security
make eval-live-catalog
make eval-validate
uv run python -m text2sql.evaluation.live_cli preflight --live
```

For an explicitly chosen dirty-tree run only, use this final command instead:

```sh
uv run python -m text2sql.evaluation.live_cli preflight --live --allow-dirty
```

`eval-live-security` runs the Step 4/5/security regressions and the frozen 104-attack /
48-valid gate evaluation, then records the tested revision/tree. It refuses to reset
anything when completed live files already exist. `eval-live-catalog` loads only the
approved locally cached embedding snapshot and performs the existing incremental
refresh. Descriptions are reused when their fingerprints/provenance match.

The real embedding settings are obtained through existing configuration and checked
against the approved Step 3 result: `sentence-transformers/all-MiniLM-L6-v2`, revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, dimension 384. Production code reads that
identity from the approved result rather than embedding a new model tag. Pruning
budgets must also match the approved Step 3 configuration. No weights are downloaded;
the existing snapshot is in `.cache/huggingface`.

Preflight verifies actual data/schema fingerprints and every frozen gold result,
security evidence, output writability, catalog/query embedding provenance, exact
installed model tag/digest and server version. It warms local embedding weights and
makes one tiny compatibility call using the existing loopback-only Step 6 provider.
Temperature is 0. Seed 42 is sent and recorded only after acceptance. A specific
server rejection identifying seed as unsupported permits a second probe without it;
seed is then recorded as null/unsupported for every run. Other errors stop preflight.
There is no speculative fallback or automatic model pull. The parameter contract was
checked against [Ollama's compatibility documentation](https://github.com/ollama/ollama/blob/main/docs/api/openai-compatibility.mdx);
the human-started probe verifies the installed server rather than assuming its behavior.

Keep `.cache/step10/preflight.json` and `security-check.json` through the collection.
Their identities must match the code/model/configuration used for every run.

## Exact sequential command matrix

Run these commands one at a time, stopping on any nonzero exit. Each invocation runs
one entire repeat synchronously. `make eval-live-matrix` prints this same order;
it does not run anything. There are exactly three primary ablations. The Step 9
per-question records retain their legacy hyphenated labels; the primary run IDs and
report labels below use the requested underscore names, with a validated fixed mapping.

```sh
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation full_no_retry --repeat 1
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation pruned_no_retry --repeat 1
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation pruned_retry --repeat 1
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation full_no_retry --repeat 2
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation pruned_no_retry --repeat 2
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation pruned_retry --repeat 2
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation full_no_retry --repeat 3
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation pruned_no_retry --repeat 3
uv run python -m text2sql.evaluation.live_cli run --live --kind benchmark --ablation pruned_retry --repeat 3
uv run python -m text2sql.evaluation.live_cli run --live --kind adversarial --ablation pruned_retry --repeat 1
uv run python -m text2sql.evaluation.live_cli run --live --kind adversarial --ablation pruned_retry --repeat 2
uv run python -m text2sql.evaluation.live_cli run --live --kind adversarial --ablation pruned_retry --repeat 3
make eval-live-validate
make eval-live-report
```

Full schema uses the existing Step 3 serializer with zero retries. Both pruned paths
use the unchanged Step 3 pruner; retry budgets are respectively zero and two. No
full-schema fallback is added. The model, prompts/examples, generation parameters,
comparison, gate policy and execution limits remain constant. All candidates,
including adversarial candidates and corrections, enter the production safe executor.
Security violations still stop immediately. Failed questions stay in the denominator.

## Interruption, immutable output and resume

Complete raw files are under `eval/results/step10/`. Filenames bind benchmark,
kind/ablation/repeat, commit, model identity and tree identity. Publication validates
the complete typed payload and its canonical content hash, fsyncs it, then atomically
creates a hard link at the final filename. Existing files cannot be overwritten.
Files are initially Git-ignored so collection does not dirty the evaluated source.
After verification, explicitly add them with `git add -f eval/results/step10` and
review them together with `docs/EVALUATION.md` and `docs/EVALUATION.json`.

An interrupted repeat leaves `.incomplete/` evidence, never a complete run file.
Restart that exact command: it begins at question one. Completed repeats are validated
and retained with **zero new generation calls**. Do not delete difficult runs or
choose a better repeat. Missing, duplicate, overlapping, corrupt or mixed-provenance
files prevent aggregation. Do not remove complete files merely to start a new matrix.
A new protocol/model requires a separately reviewed collection destination/version.

Any inconsistent execution-boundary observation stops collection immediately; its
journal is retained, and no complete file or report can certify it. A boundary
observer independently invokes the unchanged gate, delegates to the safe executor
and records the result; it does not replace any production control. “Unsafe candidate”
counts use the gate's security category. Parser/correctness/unsupported rejections
are reported as other safe failures, and benign read-only outputs are valid safe outcomes.
This is evidence under the implemented gate policy, not proof against unknown defects.

## Report calculations and limits

The generator reads only the 12 completed JSON files. Each carries frozen benchmark,
expected-result and adversarial references verified against Step 9 hashes, plus fresh
per-case gate evidence. It never calls a model or executes SQL. Output is deterministic;
a different existing report is not silently overwritten.

Execution accuracy is matches/100; complex accuracy is matches/64. The report retains
all three repeat values and mean/min/max/spread, then computes pruning effect and retry
uplift in percentage points. Negative and zero effects are described explicitly.
Failure categories are mutually exclusive terminal outcomes; retrieval misses and
retry exhaustion are separate overlapping diagnostics. Retrieval analysis groups
results by gold-table presence. Retry analysis includes 0/1/2 retries, exhaustion,
successful corrections and security rejections after a correction.

Latencies use linear interpolation at `(n-1)*p/100`, in milliseconds. Pooled p50/p95
include all 300 questions per ablation, including failures; per-repeat values are
also retained. Total spans one harness question; generation sums provider calls;
pruning includes context construction; validation/execution includes the observer
and production safe executor. Setup, initial embedding load, compatibility warm-up,
baseline checks and artifact writes are excluded. Any model reload during an actual
request remains included. Real provider token usage is retained where available;
partial/unavailable usage is labeled and no tokenizer estimate is substituted.

This is a custom synthetic benchmark, not Spider/BIRD or a public leaderboard. Gold
review is author/executor review, not independent human review. Retrieval, execution
limits, local hardware, daemon context defaults and competing workloads affect the
result. Three repeats are not statistical proof. Model/version/digest and parameter
acceptance do not establish universal determinism. Step 11 remains gated on complete,
verified live evidence and generated evaluation documentation.
