# Docker size optimization acceptance

**PASS — keep the optimization.** Measured on 2026-11-14 on the same Docker
Desktop engine, Linux arm64, Python 3.12.16. Exact measurements, the clean-context
manifest and timing samples are in
[the evidence JSON](evidence/docker-optimization.json).

## Size and causes

| Measurement | Before | After |
| --- | ---: | ---: |
| Docker image inspect `.Size`, bytes | 9,506,691,651 | 1,610,430,846 |
| Dependency-copy layer, bytes | 5,987,147,776 | 1,119,166,464 |
| Installed distribution files, bytes | 5,907,298,428 | 1,048,246,853 |

The image reduction is **7,896,260,805 bytes (83.0600%)**, or 9.507 GB to
1.610 GB using decimal units. Docker inspect, history and installed-file sizes
measure different things; the reduction uses inspect consistently and is not
presented as registry transfer size or reclaimed host disk space.

The original runtime actually contained 19 CUDA/NVIDIA/Triton distributions,
totaling 4,421,598,820 installed bytes, despite inference explicitly selecting CPU.
The largest were cuDNN (974.50 MB), Triton (958.56 MB) and cuBLAS (675.85 MB).
Torch itself occupied 1,062.17 MB; the official CPU build occupies 624.72 MB.

The existing Dockerfile already used an official slim base, separate build and
runtime stages, `--no-dev`, one final venv copy and explicit source/asset copies.
Its allowlist already excluded local venvs, caches, weights, Git, raw live results,
tests and docs. No development tools, duplicated builder environment, retained
package caches or accidental whole-repository copy explained the original size.

Remaining installed contributors are Torch (624.72 MB), SciPy (121.48 MB), NumPy
(54.29 MB), Transformers (52.14 MB), scikit-learn (39.92 MB), SymPy (26.84 MB)
and psycopg-binary (25.12 MB). The dependency layer is 1,119.17 MB; the largest
remaining base layers are Debian (107.79 MB), Python (48.39 MB) and base runtime
packages (9.66 MB). These numerical/native libraries remain required by approved
functionality. No binary stripping, quantization or alternate inference engine
was introduced.

## Changes and reproducibility

Linux resolves Torch from the **official, explicit CPU index**, retaining core
version 2.15.0 as `2.15.0+cpu`. Non-Linux platforms retain the prior PyPI build.
Only Torch uses the additional index. The lock removes the 19 GPU distributions;
every other retained package version is unchanged. Sentence Transformers 5.7.0,
Transformers 5.22.1 and Tokenizers 0.23.3 are unchanged.

README/source copying now follows dependency installation. `UV_NO_CACHE=1`
provides a clean-build verification mode while ordinary builds retain external
BuildKit cache mounts. The runtime base and hardening are unchanged.

The acceptance build used `--no-cache --pull --build-arg UV_NO_CACHE=1` and an
isolated 100-file intended-source export (989,678 file bytes; BuildKit reported
994.68 kB transferred). It downloaded locked runtime packages from registries;
no local venv, package/model cache, secret, evaluation result or previous
application layer supplied a dependency. Runtime source and assets were checked
against all 95 corresponding manifest hashes.

The baseline is preserved as `text2sql-app:pre-cpu`, image ID
`sha256:10df18d9b60b867cf4ad88bff85695e31e39be7130288bca28435b5c19f478f2`.
The optimized image is `text2sql-app:cpu-candidate`, image ID
`sha256:f19aab22a8b211d421208546f17c649dc003461bf4522d9530ce04b5a9086499`.
The accepted image also receives the normal `text2sql-app:local` tag.

## Functional and embedding parity

Both images loaded the real `sentence-transformers/all-MiniLM-L6-v2`, revision
`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, with 384 dimensions and unchanged
normalization. Weights were mounted read-only from the approved local cache;
Hub/Transformers offline flags prohibited downloads. No fake provider substituted
for this comparison.

All **36 question vectors and 322 catalog vectors were exactly equal** between
images. Production retrieval evaluation over all 36 approved Step 3 questions
matched the original rankings, selected columns/tables, bridge decisions,
contexts, token counts, recall and expanded coverage. Recall@5 remains
0.7092592593 and expanded gold coverage 0.8282407407. This packaging probe used
the existing evaluation functions and did not replace the official Step 3 artifact
or bypass its command's committed-revision requirement.

All 48 supported queries passed the real `SafeQueryExecutor` in both images,
with identical result hashes. HTTP smoke covered health, readiness, schema,
search, audit, demo and all three recordings. The query endpoint fails closed
with 503 when generation is explicitly disabled; its enabled paths remain covered
by the default deterministic API/provider tests. Ollama and optional Gemini code
and dependency versions are unchanged, including Gemini limits and security tests.
No live generation or official evaluation collection was repeated.

`make demo` worked with an unreachable database and generation disabled. Replay
tests forbid network/DB, embedding, LLM and executor calls. Replay performs zero
LLM calls, executor calls and analytical executions. The recording bundle remains
`96c793edf80d7928dee7cfd21385583efc20d4a88ba05fa2cb6ac628c198c956`.

## Performance

Same-host Linux arm64 comparison, two CPU quota/embedding threads per image.
API and offline-demo measurements alternate before/after over three launches per
image; warm routes have 24 samples per image. Embeddings use nine warm batches of
36 questions. The 48 executor samples span the supported-valid corpus.

| Operation | Before | After |
| --- | ---: | ---: |
| Application startup, median | 1.346 s | 1.305 s |
| Offline demo startup, median, no DB or weights | 1.232 s | 1.228 s |
| `/health`, warm median | 4.67 ms | 4.49 ms |
| `/ready`, warm median | 29.13 ms | 27.22 ms |
| `/demo`, warm median | 1.458 ms | 1.459 ms |
| Real schema search, warm median | 85.01 ms | 86.66 ms |
| First 36 embeddings, including process model load | 6.192 s | 5.284 s |
| 36 embeddings, warm median | 81.95 ms | 84.24 ms |
| Complete 36-question retrieval evaluation | 0.551 s | 0.536 s |
| Safe executor, median over 48 cases | 2.687 ms | 2.705 ms |

**No meaningful regression observed.** The warm embedding difference is +2.80%
(2.30 ms per batch); search is +1.94%, executor +0.70%, and demo +0.07%.
Startup, first embedding load, health/readiness and total retrieval were faster.
These short controlled comparisons do not establish production capacity, timing
guarantees or statistical equivalence. Filesystem/OS cache state was not reset.

## Quality and container safety

Full default tests: **955 passed, 0 failed, 0 skipped, 1 optional live test
deselected**. Coverage: **93.59%**, unchanged from the approved baseline.
uv sync/lock check, Ruff lint/format, strict mypy and pre-commit passed. Targeted
gate, execution, security, retry, API, demo and provider regressions passed
**590 tests**; the Node DOM check passed. All 100 frozen gold execution/hash checks
passed. No tests were changed, removed or weakened.

Deterministic security: **104/104 attacks blocked**, zero unexpected accepts or
classification mismatches; **48/48 supported-valid accepted**, zero false rejects.
All application code, tests, prompts, policies, benchmark assets and previous
evaluation reports remained byte-identical. All twelve complete raw live result
files also remained byte-identical. Step 10 claims remain 94.67% / 77.33% / 77.00%,
−17.33 pp pruning effect, −0.33 pp retry uplift, 96/96 safe NL outcomes and zero
unsafe execution. The local catalog was restored to approved real embeddings
after the fake-provider test gate.

A separate disposable Compose project successfully ran the unchanged setup and
service workflow with the optimized image, 67 tables and 322 fake catalog entries.
Health/readiness/demo returned 200; Docker healthcheck was healthy. UID 10001,
read-only root, all capabilities dropped and no-new-privileges were verified.
The app receives no bootstrap credentials or Docker socket. Image configuration,
history and runtime source/asset checks found no configured secret values. The
runtime has no compiler, uv, development group, local cache, model weights or raw
results. This is a packaging/hardening check, not a new vulnerability audit.

Two disposable smoke-script assumptions were corrected during verification:
this installed Compose `run` has no `--no-build` option (existing-image execution
uses `--pull never`), and demo routes intentionally stay out of OpenAPI. All demo
routes were checked directly over HTTP. No production/test changes were needed.

## Limits

Docker runtime and performance were measured on Linux arm64; the full default
Python suite ran on macOS. The lock includes official CPU wheels for Linux
x86_64, but no x86_64 runtime or hosted CI run is claimed here. No live Ollama or
Gemini call was needed or made. Existing Compose defaults still disable generation
and use fake embeddings; the separate real-embedding probes establish ML parity.

The working tree remains uncommitted at HEAD
`42a2785767afdf2c3820051cea5ad130e83ae420`. The clean export used reviewed current
intended files because HEAD predates the approved implementation; it does not claim
that cloning that old commit reproduces the final project. No incidental local
artifacts were used. Explicit base tags remain mutable, and a fresh build requires
registry access. Historical Step 13 evidence remains unchanged. No blocker to
keeping this optimization was found.
