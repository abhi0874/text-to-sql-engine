# Step 13 final acceptance

Status: **PASS**. Final gate completed 2026-11-13. No commit, push, hosted deployment,
new live evaluation or Gemini call was performed. Approved production behavior,
frozen benchmark truth, twelve live runs and recording bundle remain unchanged.

## Quality evidence

Both the working tree and independent intended-file export ran the default suite:
**955 passed, 0 failed, 0 required skips, 1 optional live_llm test deselected**.
Each coverage run reported **93.59%** (required minimum 85%).

- `uv sync --all-groups` / clean `uv sync --locked --all-groups`: PASS, 124 resolved
  packages; 99 installed/checked on the macOS Python 3.14.6 test host.
- `uv lock --check`: PASS.
- `uv run ruff check .`: `All checks passed!`.
- `uv run ruff format --check .`: all files already formatted.
- Strict `uv run mypy src tests eval docker scripts`: no issues in 131 source files.
- `uv run pre-commit run --all-files`: all six hooks passed. Working-tree hooks also
  ran with an explicit list of every intended addition so untracked files were covered.
- `uv run pytest -q`: 955 passed, 1 deselected in each checkout.
- `uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85`:
  955 passed, 1 deselected; 93.59% in each checkout.
- Focused gate/execution/security/demo/Gemini regression: 456 passed, including
  the approved 24 replay tests and 37 Gemini tests. No test was removed or weakened.
- `node --test tests/demo/ui.test.cjs`: 1 passed, 0 failed/skipped; all three
  recording selections, hostile text and replay-only fetches are checked inside it.

The clean export initially exposed a test that inherited real embedding identity
from a developer `.env`. Its fixture now explicitly reads the approved identity
and sets its own environment; all original assertions remain. Production live
configuration checks and pruning behavior were not changed. An empty Git repository
also failed provenance tests; locally fetching the existing base commit supplied
normal revision metadata without creating a new commit or importing working files.
Both problems were corrected before the full successful rerun.

## Docker and HTTP

The image built from the working tree and from the final clean export. Final image:
`sha256:10df18d9b60b867cf4ad88bff85695e31e39be7130288bca28435b5c19f478f2`.
Runtime Python: **3.12.16**. Uncompressed image size: **9,506,691,651 bytes**.
It preserves the approved locked ML stack, including large Linux native/CUDA
libraries; this is a material download/disk cost, not model weights.

`make container-reset` built the image, seeded **67 tables / 7,688 rows**, and
refreshed **322** fake catalog entries. `make container-up` returned healthy DB
and app containers without resetting data. The final image passed **22 HTTP
assertions** across host `make demo` and container endpoints: page/assets, session
list, all three recordings, unknown/traversal 404, `/health` 200 and `/ready` 200.
A separate host test deliberately used an unreachable DB: replay/list/recording
returned 200 while health/readiness returned 503, as documented.

Image history/config contained no actual local secrets or DB/API-key environment
values. A network-disabled image check verified UID **10001**, runtime assets and
absence of `.env`, Git metadata, local caches, raw evaluations and model weights.
Container inspection confirmed read-only root, ALL capabilities dropped,
no-new-privileges, no bootstrap credentials/API key and no Docker socket mount.
Compose publishes only loopback ports. The app received only app/query roles.

## Clean-export proof

The independent export copied only current intended publishable bytes selected by
Git-tracked plus reviewed nonignored additions. It did not reuse the original
`.env`, venv, Python/model caches or ignored Step 10 runs. A SHA-256 manifest checked
source/export equality. Its own Git index and locally fetched existing HEAD
support hooks/provenance without changing the original index or inventing a commit.
This is explicitly an **intended-file export**, not a clone of the older HEAD.

The export installed the lock into a new venv/cache, created its own `.env` from
the public example, and used a separate Compose project/volume and free loopback
ports. DB reset, fake catalog, full quality/coverage, security, gold validation,
actual HTTP/replay and application image build all passed. Model cache and raw
live results remained absent. Final media/documentation/evidence additions were
mirrored and hashes/hooks rechecked after tests; executable source remained identical.
Docker/registry build caches could be reused; no source or model cache was copied.

Dataset fingerprint:
`a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3`.
Schema fingerprint:
`e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9`.
`make eval-validate`: **100 gold queries validated/executed, 100 hashes verified**.
The original working database's real catalog was restored from its existing local
embedding cache after fake-provider testing; no weights were downloaded.

## CI, safety and integrity

Workflow **Offline quality** represents lock install/check, lint, format, strict
mypy, hooks, default tests/coverage, security and DOM tests using the pinned pgvector
Compose service. Official action versions and references are in PACKAGING.md.
Default collection selected **955/956**, excluding the one live Ollama test.
A negative proof explicitly selected `live_llm` with offline mode and failed
collection with exit 4 before execution. The guard rejects any `live_*` marker.
No live Gemini test exists. Offline HTTP/model controls are application-level,
not a packet firewall. Hosted GitHub Actions was not run; macOS tests and Linux
container smoke do not claim a hosted Ubuntu/Python 3.12 CI result.

`make eval-security` in both checkouts: **104/104 attacks blocked, 0 unexpected
accepts, 0 classification mismatches; 48/48 supported-valid accepted, 0 false
rejects**. Reverification preserved the committed security artifact.
`make eval-live-validate`: nine complete benchmark files and three complete
adversarial files, consistent provenance. All **31** saved evaluation/recording
artifact hashes remained identical. The benchmark loader also verified frozen
truth/leakage contracts. No generated SQL bypass was added.

## Claims, secrets and media

README now surfaces the measured 94.67% / 77.33% / 77.00% mean accuracies, −17.33 pp
pruning effect, −0.33 pp retry uplift and zero successful corrections. Latency
scope, custom benchmark, 100 unique questions versus 900 observations, one-model
limits, 96/96 adversarial safe outcomes and zero unsafe executions are explicit.
The original evaluation HEAD plus authorized dirty-tree identity is preserved;
packaging is not attributed to that earlier measured tree. Gemini remains optional
and never evaluated live. Raw run JSON remains ignored; report regeneration needs
the original twelve files. Aggregate/report/gate/frozen assets/provenance are included.

The intended-file and twelve-raw-file secret scans found no actual local secrets.
A 219-blob committed-history token/private-key scan found none; credential URL
matches were reviewed public example/test values. No `.env` was tracked in history.
Historical personal repository paths were sanitized. A deliberate synthetic
home-path rejection-test sentinel remains; it is not an actual personal path.
No unfinished production TODO/FIXME/pass/NotImplementedError stubs or unintended
cache/temp/model/debug artifacts were found in the intended export. This focused
packaging/secret review is not an exhaustive vulnerability audit.

Browser capture became available at this gate. The **18.5-second, five-frame,
1280×720 GIF (769,266 bytes)** shows actual clean-export replay success/results,
security rejection and evaluation tradeoffs. Frames were visually inspected;
no secrets, home paths or unrelated windows appear. No fake live execution was
animated. Ephemeral Pillow 13.0.0 assembled it without changing project dependencies.
The earlier Step 11 capture limitation is historical, not a current blocker.

Recording bundle:
`96c793edf80d7928dee7cfd21385583efc20d4a88ba05fa2cb6ac628c198c956`.
GIF SHA-256:
`baaa9971d344e88227e2a263e3ff1fdb183e963ba0a87b1c61be49d2d2de1059`.

## Remaining interpretation limits

The service is local-only and unauthenticated; audit exposes questions/SQL. Planner
estimates, row limits and per-statement timeouts do not provide a total-request
or byte/resource budget. Unsupported SQL and retrieval misses remain. Gemini's
cap is per instance and live compatibility is unverified. Host Ollama use retains
loopback restrictions. The image is large; raw official runs are local; a hosted
CI run requires publication. See LIMITATIONS.md for the full boundary.

No new commit/push was created. Prior staged work was preserved; final intended
packaging/docs/CI/test-isolation additions remain staged/unstaged/untracked as
reported by Git. Final `git status --short` has 143 entries: 122 tracked-change
entries and 21 untracked file/directory entries (including earlier approved work).
The export proves the complete intended file set, not that those
files have already been published. Project implementation/final acceptance: **complete**.
