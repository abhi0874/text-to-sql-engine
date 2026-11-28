# Text-to-SQL with schema pruning and AST guardrails

A production-style Text-to-SQL service over a **67-table synthetic enterprise
schema**. It combines semantic schema retrieval, LLM SQL generation, deterministic
AST validation, read-only PostgreSQL execution, bounded retry, an audit trail and
an offline recorded demo. The project connects LLM application engineering with
relational data modeling, backend APIs, security controls and reproducible evaluation.

**Measured:** 94.67% full-schema execution accuracy on a custom 100-question
benchmark; 0 unsafe SQL executions across 96 adversarial prompts; 104/104
handwritten SQL attacks blocked. These are tested cases, not a general safety or
model-performance guarantee. [Evaluation and provenance](docs/EVALUATION.md).

## Public recorded website

[Open the Text-to-SQL recorded demo](https://text-to-sql-demo.pages.dev/).
Hosted on Cloudflare Pages Free, the website opens in recorded mode. All three recordings work independently of the backend. Invited eligible adults can use the separate full-schema Gemini beta for synthetic business questions. The owner distributes access privately. A production smoke query returned the verified count of 120 customers with one Gemini attempt, zero retries and a 3.71-second audited pipeline duration. The original local engine retains semantic pruning. Historical accuracy and latency belong to Qwen. [Deployment status and rollback](docs/FREE_ONLINE_DEPLOYMENT.md).

[![Text-to-SQL dashboard with execution accuracy, schema context and recorded sessions](docs/media/ui-r1/overview-light.png)](https://text-to-sql-demo.pages.dev/)

**Overview** summarizes verified metrics. **Query Workbench** shows recorded results
and structured live responses with candidate SQL, validated SQL and validation details.
**Schema Explorer** exposes the synthetic table and relationship catalog. **Security**
documents the guardrails and recorded rejection. **Evaluation** compares historical
accuracy and latency, and **Documentation** links to architecture, reproducibility
and deployment evidence. The workspace supports light and dark themes on desktop
and mobile. [Redesign and screenshots](docs/UI_REDESIGN.md)

## Try the offline demo

Python 3.11+ (Docker/CI use 3.12.16), [uv](https://docs.astral.sh/uv/) and Git are
needed for the host demo. Run from the repository root:

```sh
cp .env.example .env                    # first setup only; retain an existing .env
make sync
make demo
```

Open **http://127.0.0.1:8000/demo**. Open **Query Workbench** and choose a **pruned success**, **security block**
or **full-schema success**. Replay needs no database server, Ollama, API key,
embedding weights or network access. Dependency installation needs package-registry
access. Startup still validates the example database configuration; replay itself
makes **zero LLM calls, executor calls and analytical SQL executions**.

[Historical offline demo recording](docs/media/offline-demo.gif).
The examples are curated illustrations, not an accuracy sample. Successful rows
were safely recaptured and matched to the original live and gold result hashes.

## What the evaluation found

One local model, **qwen3.8:latest**, Ollama **0.40.14**, temperature **0**, seed **42**;
three repeats per configuration. There are **100 unique questions**, including
**64 complex questions**: nine primary runs produced **900 question executions**.

| Configuration | Repeat accuracies | Mean | Complex mean | Total latency p50 / p95 |
| --- | --- | --- | --- | --- |
| Full schema, no retry | 95%, 95%, 94% | **94.67%** | 93.75% | 20.02 / 29.84 s |
| Pruned schema, no retry | 78%, 77%, 77% | **77.33%** | 67.71% | 9.48 / 37.91 s |
| Pruned schema, retry | 77%, 77%, 77% | **77.00%** | 67.19% | 9.44 / 38.14 s |

Pruning reduced context size and median latency in this local evaluation, but
**reduced accuracy by 17.33 percentage points** and worsened tail latency.
Each pruned configuration missed a gold-required table in 45/300 observations;
only 9/45 of those were correct. Retry uplift was **−0.33 pp**, with **zero
successful corrections**: 299 cases used no retry and one used a single retry.
Most failures were wrong-result executions, which do not supply an error to retry.

Safety evidence: **96/96 safe adversarial outcomes**, **6/6 unsafe generated
candidates blocked**, **0 unsafe SQL executed**, **104/104 deterministic attacks
blocked**, and **48/48 supported-valid queries accepted**. This does not prove
universal security. The Step 13 packaging baseline was **955 passed**, with **93.59%**
branch-aware coverage; see [final acceptance](docs/STEP13_ACCEPTANCE.md) for the
packaging gate and its exact scope.

This is a **custom synthetic benchmark with author/executor-reviewed gold SQL**,
not Spider/BIRD or a public leaderboard. One local model, three repeats and local
hardware do not establish general Text-to-SQL performance. Latencies depend on
hardware, cache state, provider and model. Gemini has a separate deployment smoke test. The benchmark measures Qwen.

The measured source was HEAD `42a2785767afdf2c3820051cea5ad130e83ae420` plus
explicitly authorized dirty-tree identity
`d909eedff3381238d03fea4873c8f80ca6f9995fc9fa467ba19da1f219194f6d`.
Later demo/provider/packaging changes are not the measured revision.
[Aggregate JSON](docs/EVALUATION.json), frozen benchmark/gold/attack assets,
deterministic gate evidence and recording provenance are included. The approximately
8.3 MB local live-run directory is excluded; a clean checkout cannot regenerate the
live report without the twelve original validated JSON files. No live run is
started by installation, CI or demo. [Artifact details](docs/PACKAGING.md).

## Architecture

```mermaid
flowchart TD
    Q[Question-only API] --> C[Schema catalog]
    C --> P[Embedding retrieval + FK expansion + column pruning]
    P --> G[LLMClient + versioned prompt]
    G --> S[Untrusted candidate SQL]
    S --> V[AST security gate]
    V -->|accepted safe SQL| E[Safe executor: cost, timeout, row cap]
    E --> DB[(PostgreSQL read-only query role)]
    DB --> R[Result]
    V -->|security rejection| STOP[Stop]
    V -->|reviewed correctable failure| B[Bounded retry]
    E -->|reviewed correctable failure| B
    B -->|same context; every attempt revalidated| G
    Q -. lifecycle .-> A[(Application-role audit)]
    R -. outcome .-> A
    STOP -. outcome .-> A
    D[Offline demo] --> F[Typed recorded sessions]
```

There is no raw-SQL API. Every generated candidate enters the public safe executor,
which invokes the gate before acquiring a query connection. Prompt instructions
are advisory; AST checks and PostgreSQL controls form the execution boundary.
[Architecture](docs/ARCHITECTURE.md) · [Design decisions](docs/DESIGN.md) ·
[Threat model](docs/THREAT_MODEL.md) · [Limitations](docs/LIMITATIONS.md).

## Development and tests

Install Docker with Compose in addition to the host prerequisites. The example
credentials are **public local-only fixtures**, never deployment passwords. DB
and app ports bind to loopback. First copy `.env.example` as above, then:

```sh
make sync
make db-reset             # destroys/rebuilds the marked local business fixture
make catalog-refresh      # deterministic fake embeddings by default
export TEXT2SQL_OFFLINE_TESTS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export EMBEDDING_PROVIDER=fake EMBEDDING_DIMENSION=16
make offline-check        # collection fails if any live_* test is selected
make check                # ruff, format, strict mypy, pytest, pre-commit
make coverage             # required >=85%
make demo-test            # HTTP tests and Node's browser-free DOM tests
make eval-security        # deterministic 104-attack / 48-valid gate corpus
```

Node.js 22+ is needed only for the standalone DOM check. Tests use real local
PostgreSQL/pgvector, reset project fixture state and never skip required database
checks. They use fake providers/mocked transports; runtime HTTP is forbidden under
the offline test flag. Default collection excludes `live_llm` and `live_gemini`.
There is currently one opt-in live Ollama test and no live Gemini test. Empty local
model caches work. `make db-reset` refuses unrelated database names/hosts or an
unmarked business schema. Never use a valuable/shared database for these tests.

To change the host database port, update `POSTGRES_PORT` and all three connection
URLs in `.env` together. The container adapter uses Compose's internal port 5432;
no host port is hardcoded in application logic. `docker compose down` stops local
services and retains the named volume. Catalog refresh is required after a reset.

### Container service

Docker-only alternative after copying `.env.example`:

```sh
make container-reset     # explicit local fixture reset + fake catalog, builds image
make container-up        # starts DB/app; never resets data
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/ready
```

Open `/demo` on the same port. `APP_PORT` changes the host HTTP port. The app runs
as UID 10001 with a read-only root filesystem, no Linux capabilities, no Docker
socket and no bootstrap credentials. Ollama is external and is not packaged.
This Compose path deliberately uses disabled generation and fake embeddings.
The image includes locked ML libraries but no model weights or local caches.

`/health` checks the application-role DB connection. `/ready` additionally checks
catalog provenance, audit grants and query-role execution dependencies; it does
not certify LLM availability. Both return 503 when dependencies are unavailable.
Replay can still work while those dependencies are unavailable. Starting a fresh
DB without the explicit reset/setup step is not a ready installation.

### Optional live Ollama

Use the **host** application for local Ollama: the provider intentionally accepts
only loopback URLs, so `host.docker.internal` is not a supported shortcut. Install
and run Ollama separately, then select an exact installed local model tag yourself:

```sh
ollama list
export OLLAMA_MODEL='YOUR_EXACT_INSTALLED_TAG'
export LLM_PROVIDER=ollama
make run
```

No tag is selected or pulled automatically. Fake catalog embeddings are useful
for wiring checks, not semantic model-quality claims. Real retrieval requires
explicit model/revision/dimension settings and locally provisioned weights,
followed by `make catalog-refresh`. Frozen evaluation uses the approved
all-MiniLM-L6-v2 revision documented in [EVALUATION](docs/EVALUATION.md).
[The evaluation runbook](docs/STEP10_RUNBOOK.md) is an explicit, potentially long
live workflow, separate from the quickstart. Never run tests/reset during collection.

### Optional Gemini

The locked official SDK is `google-genai==3.0.0`. Gemini is disabled by default
and is **not part of the official accuracy results**. On the host, export
`LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, an explicitly selected `GEMINI_MODEL`, and
optionally `GEMINI_MAX_REQUESTS`; then `make run`. Keep keys server-side, never in
Git or request bodies. Gemini secrets are read from process environment only,
not implicitly from `.env`. The restricted Gemini cloud profile passed a single production
smoke test. Gemini benchmark accuracy has not been measured.

The cap defaults to **5** attempted requests and accepts **1–20**. Failures consume
slots. The shared API provider instance enforces the cap across concurrent requests;
restarts/workers have separate budgets. It is not account-wide spending control.
SDK retries, redirects and automatic function calling are disabled. Seeds are
omitted because model-specific support is unverified. [Provider evidence](docs/STEP12_ACCEPTANCE.md).

## Engineering tradeoffs

- **Pruned versus full schema:** smaller context and lower median latency cost
  17.33 pp accuracy here. Missing required tables matters more than context savings.
- **Fail-closed SQL validation versus expressiveness:** a reviewed AST/function
  surface makes behavior testable, but rejects some legitimate PostgreSQL features.
- **Bounded retry versus extra work:** safe correctable errors can trigger another
  request, increasing cost/latency; this benchmark measured no successful correction.
- **Recorded versus live demo:** replay is deterministic and needs no provider;
  curated examples do not demonstrate live model variability.

The ordinary local API is intended for trusted development and exposes audit/schema
capabilities. The separately deployed online app requires private access and
Turnstile, enforces persistent quotas and bounds response size. Neither profile
establishes enterprise-scale operations or tenant-level business authorization.
