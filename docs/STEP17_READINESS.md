# Step 17 — publication readiness

The intended public repository contains 260 files listed in [the publication manifest](evidence/step17-publication-manifest.json). Verification results are in [the evidence record](evidence/step17-readiness.json).

## Publication decision

The current branch is `main`, HEAD `42a2785767afdf2c3820051cea5ad130e83ae420`. Five commits predate the pending worktree changes. The existing index also holds earlier project work. No remote is configured. Preserve both index and worktree until the explicit Step 18 publication review.

Propose `abhi0874/text-to-sql-engine` as the destination, subject to owner approval and availability. Prepare the final work on a `codex/publication-readiness` branch in Step 18, retain the five historical commits and review selected paths against the manifest. Recommended commits group the core/evaluation work, demo/packaging, restricted deployment and final publication documentation. Review the existing index before committing. Repository creation, visibility, license choice, commits and push each require the applicable Step 18 authorization.

No license file or declared project license exists. No license was added. Public visibility alone does not grant an open-source license. The owner should decide whether to retain the current licensing status or authorize a specific license before describing this as open source. Dependency licenses and the embedding model's license remain applicable to their respective components.

## Publication and privacy audit

Known project runtime secrets, local database passwords and credential patterns produced zero matches in candidate worktree content, staged content and reachable history. The scan covered 396 named history objects across five commits. This is a bounded secret/privacy review, not a guarantee that every possible unknown credential can be recognized. Local Cloudflare Wrangler metadata was excluded and preserved in place. The only absolute home-path literals in intended content are synthetic redaction test inputs. Environment examples use explicitly fake local credentials.

Reviewed all five frames of the recorded-demo GIF and its metadata. They contain the synthetic recorded interface, without browser chrome or credentials. Recording JSON, benchmark assets and deployment evidence retain public model, audit, project and deployment identifiers. These identifiers are not authentication credentials. The private invite, provider keys, database credentials and raw operational logs remain ignored. The previously exposed dedicated package token was revoked in Step 16 and is absent from the intended export and history.

The source review traced the invite/origin/Turnstile boundary, durable accounting, AST parse/resolve/round-trip gate, read-only executor and safe response rendering. Existing deterministic tests independently verify these boundaries. This review makes no universal security or production-scale claim.

## Clean-copy evidence

A separate export installed the lock into a fresh environment and package cache, with no production credentials, model cache or raw live results. Only public example credentials configured its disposable Compose project `text2sql-step17-clean`. It initialized 67 tables and 7,688 rows with the approved dataset fingerprint and 322 fake catalog objects with the approved schema fingerprint. Default offline testing used fake providers and prohibited real HTTP transports and model downloads.

Results were 1,029 passed, zero failures, zero skips, one optional live deselection and 93.81% coverage. Ruff, format and strict mypy passed. Deterministic security blocked 104/104 attacks with zero classification mismatches and accepted 48/48 supported queries. Two DOM tests passed. Desktop 1440 × 900 and mobile 390 × 844 clean-export browser checks played all recordings without external requests, failed assets, browser errors or document overflow.

A no-cache build from the isolated source export produced `text2sql-step17:verify`, Linux arm64, 1,610,532,502 bytes. This verifies build reproducibility, not byte-identical images or end-to-end latency equivalence. Dependency registries were required for installation and build. Docker base/toolchain layers can be shared by the engine; no project package/model cache was copied into the export. Default tests used no live provider or production database.

## Historical evidence and CI

The twelve locally preserved Step 10 files validated. The frozen benchmark, adversarial assets and recordings retain their approved identities. Original raw live files remain excluded under `eval/results/step10/`. The public aggregate, methodology and frozen questions permit inspection, but a new checkout cannot regenerate the historical aggregate from absent raw results. A new live collection requires its own explicit authorization, model and environment.

The [public demo](https://text-to-sql-demo.pages.dev/) defaults to recordings. The full local application retains semantic pruning. The restricted cloud profile uses the full schema and Gemini. Historical Qwen accuracy is distinct from the Gemini preview and production smoke tests. Their provenance remains in the original evaluation and deployment records.

`Offline quality` uses push/pull-request triggers, contents-read permission, disabled checkout credential persistence, Ubuntu 24.04 and pinned official action release tags. Tags were verified against the official repositories. The workflow uses disposable example credentials, the project HBA file and pgvector PostgreSQL 17. This step adds the lightweight lock check and both static-demo DOM checks after export. Hosted CI has not run. Its Linux execution, platform dependencies and provider availability are Step 18 acceptance gates. Action tags and base-image tags remain mutable.

Local Markdown file links resolve. No application code or live infrastructure was changed. The publication export excludes caches, local keys, DB volumes, weights, logs, generated distributions and raw live collections. No commit or push was performed.
