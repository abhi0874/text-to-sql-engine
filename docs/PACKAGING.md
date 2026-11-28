# Packaging and reproducibility

## Local workflows

Use the tested commands in [README](../README.md). Docker and CI use Python
3.12.16, uv 0.11.26 and `pgvector/pgvector:0.8.0-pg17`. Versions are explicit tags;
base-image tags are not immutable digests and should be reviewed for updates.
The dependency graph comes from `uv.lock`; no package upgrade or model selection
is implicit in startup. Registry downloads are needed on first installation.

The multi-stage image retains the source-relative runtime layout rather than
claiming a standalone wheel contains the web/policy/recording assets. It installs
no development group. BuildKit caches stay outside the final image. Linux uses
the official PyTorch CPU index for `torch==2.15.0+cpu`; other platforms retain
PyPI's `2.15.0`. The explicit index applies only to Torch. The real embedding
implementation already selects CPU, so no inference or model setting changed.
All other retained dependency versions are unchanged.

The verified Linux arm64 image measures **1,610,430,846 bytes** using Docker
image inspect, down **83.06%** from **9,506,691,651 bytes** with the GPU packages.
No weights, local caches, development tools or raw evaluation results are included.
See [Docker optimization evidence](DOCKER_OPTIMIZATION.md) for exact vector and
retrieval parity, performance comparisons, quality checks and measurement limits.
The earlier [Step 13 record](STEP13_ACCEPTANCE.md) remains historical evidence.

For a build that ignores both previous application layers and uv package caches:

```sh
docker build --no-cache --pull --build-arg UV_NO_CACHE=1 -t text2sql-app:local .
```

This requires registry access, but no local venv, model cache or evaluation output.
Ordinary builds can still use the external BuildKit dependency cache. README and
source copies follow dependency installation so unrelated documentation edits do
not invalidate the main dependency layer. CPU package selection follows the
[official uv PyTorch integration](https://docs.astral.sh/uv/guides/integration/pytorch/)
and [official PyTorch CPU wheel index](https://download.pytorch.org/whl/cpu/torch/).

`make container-reset` explicitly resets the marked local fixture and refreshes
fake embeddings. Its short-lived setup container shares the local DB's network
namespace, so the existing setup guard still sees loopback. It is the only
application-image service receiving the bootstrap URL. `make container-up` starts
the app and database without resetting. The adapter rewrites only container host
and port while preserving role/password/database from validated URLs; normal app
traffic uses Compose DNS `db`, not a host-specific published port. The ordinary
app runs without bootstrap credentials, as UID 10001, with capabilities dropped,
no-new-privileges, read-only root and a temporary `/tmp`.

Compose's app path uses fake embeddings and disabled generation. Use the host
workflow for optional Ollama/Gemini; the loopback-only Ollama restriction is not
relaxed for containers. The separate lightweight cloud deployment and its production smoke evidence are documented in [the deployment guide](FREE_ONLINE_DEPLOYMENT.md).

## CI

`.github/workflows/quality.yml` (Offline quality) installs the lock, checks lock
consistency, Ruff lint/format, strict mypy, pre-commit, offline collection, default
pytest/coverage (85% minimum), deterministic security and Node DOM checks. The
pgvector dependency starts through the same Compose definition after checkout;
this also installs the custom role-restricting HBA file used by integration tests.
No secrets are supplied; `.env.example` provides public disposable local credentials.

The default expression excludes `live_llm` and `live_gemini`. With
`TEXT2SQL_OFFLINE_TESTS=1`, collection raises an error if any selected test has a
`live_*` marker or lives under `tests/live/`, even when `-m` overrides defaults.
HTTPX's real synchronous transport is forbidden; mocked transports remain usable.
HF/Transformers offline flags and fake embedding configuration prevent model
fetches. This is application-level enforcement, not a packet-level network sandbox.
No live Gemini test exists; the sole live Ollama test is intentionally deselected.

Official action release versions were checked during Step 13:
[checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1),
[setup-python v7.1.0](https://github.com/actions/setup-python/releases/tag/v7.1.0),
[setup-uv v10.3.3](https://github.com/astral-sh/setup-uv/releases/tag/v10.3.3).
The implementation follows the official
[uv Docker guide](https://docs.astral.sh/uv/guides/integration/docker/),
[uv Actions guide](https://docs.astral.sh/uv/guides/integration/github/) and
[Compose service reference](https://docs.docker.com/reference/compose-file/services/).
The Python tag was verified against the
[official image manifest](https://github.com/docker-library/official-images/blob/master/library/python).
No hosted workflow run is claimed until the repository is published and Actions
actually runs. The local acceptance record identifies what was executed here.

## Intended publishable evidence

Keep the frozen benchmark, gold/result hashes, comparison modes, labels, attack
assets and few-shots unchanged. Include `docs/EVALUATION.md`, its aggregate JSON,
`eval/results/ast-gate-v1.json`, deterministic harness-validation results, and all
three recordings plus their bundle manifest. These are synthetic, reviewed
artifacts; harness-validation results are not live accuracy measurements.

The approximately 8.3 MB `eval/results/step10/` directory remains ignored. It
contains local raw runs and an abandoned incomplete journal; neither is necessary
for demo/default tests. The official aggregate identifies the twelve complete
input files and their hashes. Report regeneration and independent per-question
analysis require those original raw inputs; the aggregate alone cannot reproduce
the official live run. No run is launched or rewritten by packaging.

The official evaluation identifies HEAD
`42a2785767afdf2c3820051cea5ad130e83ae420` plus authorized dirty-tree hash
`d909eedff3381238d03fea4873c8f80ca6f9995fc9fa467ba19da1f219194f6d`.
The final packaging checkout is a later state, not that evaluated revision.

## Clean-export method

The final gate uses a disposable **intended-file export**, not `git clone HEAD`:
HEAD predates approved staged/uncommitted implementation. The export copies current
bytes of Git-tracked files plus reviewed, nonignored intended additions, with a
per-file SHA-256 manifest. It excludes `.git`, `.env`, all local caches, environments,
model weights, coverage output and ignored live results. It creates its own Git
index and fetches the existing base commit locally for revision metadata (no
working files, hooks or local configuration are fetched). Thus provenance tests
have a real HEAD and pre-commit can inspect every intended file without altering
the original repository index. No new commit/push is performed.

The exported root starts with no `.env`/venv/cache. It installs dependencies from
the lock, copies only `.env.example` to a new local `.env`, and uses a separate
Compose project/volume and independently chosen loopback ports. The acceptance
record includes reset/fingerprint/catalog, HTTP/demo, full default suite/coverage,
static checks and a Docker build from those exported bytes. Reusable registry and
Docker build caches are permitted; no source/model/local result cache is copied.

## Media

`media/offline-demo.gif` contains five actual browser captures from the clean-export
UI at 1280×720, totaling 18.5 seconds. It shows recorded success/results, a blocked
candidate and evaluation tradeoffs. The UI labels the mode as offline recording;
no generation, model download or analytical execution occurred during capture.
Every frame was inspected for secrets, machine paths and unrelated window content.
The GIF is approximately 0.77 MB and contains no image metadata with local paths.

Browser access was unavailable during Step 11 but became available during the final
gate; no fallback-only claim remains. An ephemeral Pillow 13.0.0 utility assembled
the captures (save_all, append_images, per-frame duration, loop and disposal per
[official GIF documentation](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#gif)).
No media library, browser dependency or model was added to the project lock.
