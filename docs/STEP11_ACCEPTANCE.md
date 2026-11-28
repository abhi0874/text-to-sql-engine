# Step 11 acceptance evidence

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Status: PASS. Steps 12 and 13 have not started.

## Delivered and verified

`make demo` printed http://127.0.0.1:8000/demo and started the existing FastAPI
application with OLLAMA_MODEL unset. Real HTTP checks returned 200 for the UI,
CSS, JavaScript, session list and all three known recordings; unknown IDs,
encoded traversal and encoded absolute paths returned 404.

Recordings: `pruned-success` (enterprise-012), `security-block` (nl-023),
`full-success` (enterprise-007), all sourced from Step 10 repeat 1. Successful
result rows were safely recaptured and matched to both live and gold hashes.
The security recording was never analytically executed.

Bundle SHA-256:
`96c793edf80d7928dee7cfd21385583efc20d4a88ba05fa2cb6ac628c198c956`

24 Step 11 tests passed with network connections, database connections, model
imports, provider calls and executor calls forbidden during replay. Replay LLM,
executor and analytical execution counts: zero. Node DOM tests exercised all
three selections, checked HTML element references, inserted hostile text and
verified replay-only fetches. No raw SQL endpoint, audit-history fetch or live
fallback exists. Production OpenAPI paths remain unchanged; presentation routes
are documented separately.

Metrics are checked against unchanged EVALUATION.json, including 94.67%, 77.33%,
77.00% accuracy, -17.33 pp pruning effect, -0.33 pp retry uplift, median latencies
20.02/9.48/9.44 s, 96/96 safe outcomes and 6/6 unsafe candidates blocked.

## Quality

- Required prior security/gate/execution/retry/API regression: 529 passed.
- Full default suite: 918 passed, zero failures/skips, one optional live_llm test
  deselected. Coverage suite has the same totals; production coverage 93.52%.
- uv sync and lock check, Ruff lint/format, strict mypy and pre-commit passed.
- No Step 10 raw result JSON or generated evaluation report changed; frozen asset
  loader also verified benchmark/gold/few-shot/adversarial identities.
- No prior test was weakened. Demo routes were excluded from the production
  OpenAPI schema to retain its existing exact contract.

## Limits for later steps

Visual browser inspection was unavailable: local browser access is disabled in
Work settings, agent-browser is absent, and the design renderer lacks its browser
library. No screenshot or visual-inspection pass is claimed. Actual HTTP and
JavaScript/DOM verification passed. The requested uppercase offline badge takes
precedence over the design skill's sentence-case preference.

The demo reads existing validated repository configuration but does not connect
to PostgreSQL during replay. Health/readiness and production routes still require
their usual dependencies. Distribution must include web/ and recordings/ beside
the application checkout; standalone wheel packaging is outside this step.
Recordings are curated illustrations; hashes identify content, not signatures.
The local server is bound to loopback. No hosted deployment, CI, GIF or final
packaging was added.
