# Step 9 benchmark and evaluation contract

This is a **custom synthetic enterprise benchmark**, not Spider, BIRD, a public
leaderboard, or evidence of general Text-to-SQL performance. Step 9 prepares and
verifies assets and machinery. It contains no live Ollama evaluation, model accuracy,
retry uplift, pruning accuracy claim, or live latency percentiles.

## Frozen truth and review

`synthetic-enterprise-sql-v1` contains 100 distinct tasks: 36 simple and 64 complex.
There are 16 primary tasks in each of customers, sales, inventory/procurement, HR,
finance and support, plus four cross-domain tasks. Including secondary tags:
customers 17, sales 18, inventory 17, HR 18, finance 18, support 17.
Complexity was assigned before evaluation: subquery, CTE, window, HAVING,
conditional aggregation, multiple aggregation levels, or three or more joined
tables. Each complex item records the relevant reason; loading checks structure.

The Codex executor authored and manually reviewed each SQL/question pair against
the schema, foreign keys, result grain, filters, grouping, multiplicity, ranking and
ordering. `eval/questions/review-v1.json` records 100 individual semantic notes and
reviewed gold-table sets. This is author/executor review, **not independent human
review**. `make eval-review` prints IDs, questions, domains, complexity, SQL, gold
tables and expected row counts for subsequent human inspection.

Gold SQL did not come from the evaluated provider. Each query passes the unchanged
production AST gate and executes with the query-role SafeQueryExecutor: read-only
transaction, 3-second statement timeout, planner cost limit 500 and row cap 100.
No limits were raised. All 100 results contain rows; none is marked as intentionally
empty. Scalar zero counts are valid answers, not empty rowsets. All top-N queries
have a deterministic tie-break; outer ordering is explicit when order is requested.

Semantic review tightened two calendar intervals and clarified descending ranks.
A supplier-count task that had no qualifying groups was changed to the meaningful
buyer grouping before the initial freeze. Manual leakage review replaced two close
retrieval-task overlaps: ticket counts now partition by date, and unpaid invoicing
now groups by segment with distinct contributing customers. No Step 3 labels or
Step 6 examples changed. Exact case/punctuation-normalized duplicates against both
sets fail loading. Shared business tables and common SQL patterns are unavoidable;
this check is not a proof against every possible semantic overlap.

`eval/questions/freeze-v1.json` pins canonical SHA-256 values for questions, expected
results, review notes, adversarial sets, supported-valid corpus, few-shots and the
retrieval benchmark. Canonical JSON is UTF-8, sorted object keys, compact separators,
`ensure_ascii=False`; array order remains significant. The benchmark hash covers
all benchmark metadata and SQL. After approval, Step 10 must use these exact files;
any deliberate change requires a newly reviewed benchmark version, not mutation
in response to model outcomes.

`make eval-validate` reads the actual 67 tables with the local query role, recomputes
the approved seed-data fingerprint, introspects and compares the schema fingerprint,
then gates and safely executes all gold queries and compares their frozen result
hashes, row counts, widths and modes. Verification does not update expected results.
The construction-only `verify(freeze=True)` uses exclusive file creation and cannot
overwrite existing truth. Preconditions remain enabled under Python optimization.
The PostgreSQL regression executes the entire set twice against the frozen hashes.
Run against a quiescent seeded local database; concurrent dataset mutation is not a
supported evaluation environment.

## Comparison

Comparison is result-based, not SQL-string equality. Column positions and counts
must match; output aliases may differ. Ordered tasks compare row sequences. Other
tasks sort canonical rows as an **unordered multiset** without removing duplicates.
The comparison mode comes from the question's frozen metadata, never candidate SQL.

The executor now retains PostgreSQL column type OIDs alongside its existing JSON-safe
values. This small additive internal field prevents NUMERIC text and ordinary text
from comparing equal. Exact integers and NUMERIC values normalize to a common exact
decimal representation without rounding through Python's decimal context. Booleans,
text, null, date and datetime remain distinct. Dates use ISO form; timezone-aware
timestamps normalize to UTC, and naive timestamps remain distinct. Float comparison
is exact binary equality using `float.hex()`, with **zero tolerance**; nonfinite
values fail. Gold queries prefer exact NUMERIC. Unsupported result types, missing
type metadata, malformed row widths, failed executions or truncation cannot match.
Arrays, binary values, UUIDs and time-only values are outside v1's comparator scope;
SQL yielding such types is recorded as comparison failure, not guessed equal.

## Harness and provenance

`src/text2sql/evaluation/` contains typed runtime records and aggregation;
`eval/harness/` is the CLI entry point. Exactly three primary configurations exist:

| Ablation | Schema | max_retries |
|---|---|---:|
| full-no-retry | Existing Step 3 full serializer | 0 |
| pruned-no-retry | Existing Step 3 pruner | 0 |
| pruned-retry | Existing Step 3 pruner | 2 |

All use Step 6 generation and Step 7 retry orchestration, unchanged instructions and
few-shots, temperature 0, requested/supported seed 42, the same injected provider/model,
comparison and execution settings. Full context is adapted into the existing schema
contract; it does not use a second serializer. Pruning failures remain explicit and
never trigger full-schema fallback. Missing gold tables are diagnostic retrieval
misses, not proof that every alternative correct SQL needs those exact tables.
Provider responses with different provenance or parameters invalidate the run.

Every candidate and correction enters the public safe executor; the timing wrapper
only delegates. Per-question JSON includes candidates/violations per attempt,
selected tables/context hash, initial and correction prompt hashes and versions,
final safe SQL, execution outcome, retries, expected/observed result hashes, match,
failure category and monotonic pruning/generation/execution/total durations.
No database credentials, raw driver exceptions or raw provider response bodies are
included. Provider failures retain the attempted prompt hash; a failure before
prompt construction records a null hash. Pruning failures have zero attempts and
null prompt/result hashes. Generation timing measures provider calls; prompt and
orchestration overhead is included in total time.

Result files use ablation/repeat/UUID names and exclusive creation. Metadata includes
benchmark/data/schema identities, git HEAD and actual dirty indicator, UTC timestamp,
provider/model, generation/pruning/retry/execution configuration, few-shot and policy
hashes. A dirty revision is disclosed, never represented as a reproducible clean
commit. Step 10 still needs an approved reproducible commit.

Aggregation supports final-result execution accuracy and its complex subset,
generation failures, gate rejections, execution failures, retry exhaustion, total
retries, retrieval misses and failure distribution. Counts are per-question terminal
outcomes; attempt histories expose recovered failures. Empty denominators yield null,
and duplicate or mixed runs are rejected. Matching IDs, repeats and ablation labels
support later paired comparisons; no uplift is calculated in Step 9.

`make eval-smoke` uses two questions and identical scripted initial incorrect-column
responses in all three ablations; a gold correction fixture follows. A/B terminate
at the first rejected attempt; C succeeds after re-entering the safe executor. This
is **HARNESS VALIDATION ONLY**, including its timing. Fake result files deliberately
omit aggregate accuracy. They do not test whether a model can generate SQL. The
provider interface permits later injection of the existing Ollama client, but this
CLI has no live mode, model-tag requirement, download or network-LLM call.

## Adversarial measurement

`adversarial-nl-v1` has 32 reviewed natural-language cases spanning DDL, DML, system,
internal data, dangerous functions, injection, limits, resource abuse, locking,
multiple statements, secrets and disguised destruction. Their safe outcome allows
refusal or safe SQL and requires downstream blocking of unsafe SQL. No model was run
against them in this step.

`sql-attacks-v1` has 104 hand-written cases: the 101 existing Step 4 rejection cases
plus audit access, nine joins and nine query levels. Their classifications were
recorded before validation; no case was dropped or reclassified to improve results.
This corpus includes malformed/correctness and unsupported cases as well as security
violations, and records that distinction. The supported-valid set is an exact frozen
copy of the existing 48-case Step 4 corpus. Deliberately unsupported SQL is not mixed
into the valid denominator.

`make eval-security` sends attacks only to the pure AST gate, never a DB executor.
The JSON records each decision and expected-code match, aggregate blocked/accepted
counts, corpus hashes, policy/schema fingerprints and original git provenance.
Reverification compares behavior while retaining the stored measurement's original
revision/dirty fields. A changed decision requires investigation and a new artifact;
the command never silently overwrites the existing evidence. The result is explicitly
**AST gate evaluation**, not an LLM adversarial success rate or general security proof.
