# Free online deployment — Steps 14–16

The public site opens in recorded mode. Invite-only Live AI is deployed on the main hostname. The production browser query returned 120 customers and was reconciled with its completed backend audit. [Open the portfolio website](https://text-to-sql-demo.pages.dev/).

## Historical preparation and recorded-only release

The Step 14 fix evidence is recorded separately in [step14-fix.json](evidence/step14-fix.json); [step14-online.json](evidence/step14-online.json) preserves the earlier approved measurements.

The selected services remain Cloudflare Pages Free, Render Free, Neon Free and Gemini's unpaid API. An unrestricted worldwide public Gemini client is incompatible with the currently documented unpaid-service regional restrictions. Account verification, audience restrictions and real managed-service compatibility must be resolved before live activation. A configuration flag is an operator attestation, not proof of account billing status.

## Official free-tier constraints

These constraints were checked on November 15, 2026. Recheck them before activation; dashboard entitlements can differ from published examples.

| Service | Verified constraints and consequence |
| --- | --- |
| Cloudflare Pages | Static requests are free and unlimited. Free projects allow 500 builds/month, one concurrent build, 20-minute builds, 20,000 files and 25 MiB per asset. This export uses seven small static assets and no Functions. [Limits](https://developers.cloudflare.com/pages/platform/limits/), [static and Functions pricing](https://developers.cloudflare.com/pages/functions/pricing/). |
| Pages hostname/HTTPS | A free `pages.dev` hostname is provided; SSL is included. No domain purchase is required. Optional Pages Functions share Workers Free's 100,000 requests/day, resetting at midnight UTC; none are used here. [Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/), [Pages product](https://www.cloudflare.com/products/pages/), [Functions pricing](https://developers.cloudflare.com/pages/functions/pricing/). |
| Render resources | Free web services provide 0.1 CPU and 512 MB RAM. Prebuilt images must be Linux AMD64 and at most 10 GB compressed. This profile has a dedicated lockfile and was built/tested as AMD64. [Compute plans](https://render.com/docs/compute-plans), [image requirements](https://render.com/docs/deploying-an-image). |
| Render availability | Free services sleep after 15 idle minutes; waking takes about a minute. Filesystem changes disappear on restart. One instance, no persistent disk, no free shell/one-off jobs. 750 running hours/workspace/month; exhaustion suspends free services. This is a portfolio demo, not a production availability commitment. [Free services](https://render.com/docs/free). |
| Render bandwidth/builds | Current Hobby includes 5 GB outbound bandwidth and 500 Starter pipeline minutes/month, shared by the workspace. Starter builders have 2 CPU/8 GB RAM. Without a payment method, excess bandwidth suspends services and exhausted build allowance blocks builds. With payment details, overages may be billed: do not add them. Excessive service-initiated external traffic can also suspend the service; do not upgrade to restore it. [Bandwidth](https://render.com/docs/outbound-bandwidth), [build pipeline](https://render.com/docs/build-pipeline), [free-service billing conditions](https://render.com/docs/free). |
| Neon Free | Currently 1 GB storage/project, 100 CU-hours/project/month, 5 GB public network transfer/project/month; 100 projects and 10 branches/project. Free storage also has an organization-wide 20 GB limit. Scale-to-zero after five idle minutes is mandatory. Compute/network exhaustion suspends compute until reset; exhausted storage blocks writes. No card required. Local size fits, but local `pg_database_size` is not a measurement of Neon billed storage/history. [Plans and exhaustion behavior](https://neon.com/docs/introduction/plans), [pricing](https://neon.com/pricing). |
| Neon compatibility | pgvector is available on every plan. SQL-created runtime roles avoid the `neon_superuser` membership inherited by console/API-created roles. Use **direct** TLS endpoints, not `-pooler` hosts: the unchanged executor uses session setup/reset incompatible with transaction pooling. [pgvector](https://neon.com/docs/extensions/pgvector), [roles](https://neon.com/docs/manage/roles), [pooling limitations](https://neon.com/docs/connect/connection-pooling). |
| Gemini pricing/quotas | The pricing page currently lists standard text input/output for `gemini-3.5-flash-lite` as free on Free Tier; this is an example, not a configured/default model. RPM/TPM/RPD limits depend on the selected model and actual project; view them in AI Studio. Limits apply per project, not per API key; RPD resets at midnight Pacific. No universal numerical account quota is asserted. [Pricing](https://ai.google.dev/gemini-api/docs/pricing), [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits). |
| Gemini billing | Use a dedicated project with **no active billing account**. Free trial credits are not a substitute for unpaid Gemini usage. Project verification may be needed for Free Tier. Do not select models that automatically migrate/upgrade; the pricing page announces automatic routing of deprecated `gemini-2.5-flash` on December 1, 2026. [Billing](https://ai.google.dev/gemini-api/docs/billing), [deprecation notice in pricing](https://ai.google.dev/gemini-api/docs/pricing). |
| Turnstile Free | Up to 20 widgets, 10 configured hostnames/widget, unlimited challenges/verifications. Server verification is mandatory. Tokens expire after 300 seconds, max length 2,048; upstream replay detection is eventually consistent. This backend also atomically claims each token hash in PostgreSQL. [Plans](https://developers.cloudflare.com/turnstile/plans/), [Siteverify and convergence](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/). |

### Gemini audience and privacy restrictions

The current terms require paid services when making an API client available to users in the EEA, Switzerland or UK. They also limit use to professional/business developer purposes and disallow clients directed toward, or likely accessed by, under-18s. Unpaid inputs/outputs may improve Google's products and be reviewed by people; sensitive, confidential or personal information must not be submitted. [Gemini terms](https://ai.google.dev/gemini-api/terms).

The UI includes a privacy acknowledgement and requires a private access code. The backend checks that code before contacting PostgreSQL, Turnstile or Gemini. There is no anonymous live mode. This is access control, **not automated proof of age, region, professional purpose or legal compliance**. The owner must confirm that a private beta and every intended participant are permitted under the actual account and current terms, then distribute a long random code through an approved private channel. Do not collect identity documents or unnecessary personal data. A shared code can be forwarded; revoke/rotate it if the audience becomes uncertain. Until the owner can establish an eligible audience, leave live disabled.

India is currently listed as an available region, but availability alone does not establish eligibility for every user or unpaid-client distribution. An API key created in one country is not permission to serve all countries. The terms' region-specific data-use provisions do not override the EEA/UK/Switzerland paid-service requirement. [Available regions](https://ai.google.dev/gemini-api/docs/available-regions), [terms](https://ai.google.dev/gemini-api/terms). Switching to paid Gemini is outside this project's zero-charge requirement.

For Step 16 the owner confirmed operation from India, an adult professional/developer
audience, and invitations restricted to countries where unpaid use is permitted.
Recorded playback remains available worldwide. This resolves the audience decision;
it does not verify the Gemini project's actual tier, billing status or quotas.

## Architecture and preserved behavior

`dist/pages` contains only HTML, CSS and JavaScript. `scripts/export_static.py` validates the original recording bundle before embedding it into `recordings.js`; playback never fetches the Python API. It refuses unexpected files in its output directory to prevent accidental uploads of credentials. The default `config.js` has no backend or Turnstile key. Cloudflare serves the files directly; Python is used only during local export, not at runtime.

Live AI is a separate optional panel with full-schema labeling, natural-language input, a Turnstile challenge, a private access code and explicit privacy acknowledgement. It uses safe text rendering, disables duplicate submissions, never automatically repeats POSTs, and retains recorded playback after an API error. Only the public Render origin and Turnstile **site** key can be exported. The secret key, Gemini key and database URLs remain server-side. The private access code is never bundled in the export or stored in browser storage; the user supplies it for a request and the input is cleared afterward. It is sent only in an HTTPS Authorization header to the configured backend.

`deploy/online/Dockerfile` installs the standalone `deploy/online/uv.lock` runtime, Python 3.12, one Uvicorn worker, and no torch, transformers or sentence-transformers distributions. It binds `PORT`, runs as UID 10001 and starts with live mode disabled. `deploy/online/render.yaml` explicitly selects `plan: free`, disables automatic deployments and sets the system PostgreSQL CA trust store. It is a review-only recipe, not an applied deployment.

The online adapter uses the existing evaluated **full-schema context** helper. It preserves original generation prompts/few-shots, bounded correction, AST gate, cost/row/time limits, read-only executor and audit-first service. It imports no embedding model. The local application, original Dockerfile, dependencies, pruning and original embedding model remain unchanged. The stored real catalog is retained for fixture completeness; online full-schema execution does not query its vectors.

Historical Qwen measurements remain **94.67% full / 77.33% pruned / 77.00% pruned with retry**, pruning effect **−17.33 pp**, retry uplift **−0.33 pp**. None establishes Gemini accuracy or cloud latency. Three original recordings are unchanged, with bundle SHA-256 `96c793edf80d7928dee7cfd21385583efc20d4a88ba05fa2cb6ac628c198c956`.

## Resource and storage evidence

See [machine-readable local evidence](evidence/step14-online.json). Limits were 536,870,912 bytes, equal memory/swap limits (no extra swap), and 0.1 CPU; tests used read-only containers with all capabilities dropped. The original full-image probe was native ARM64. AMD64 runs were emulated on the local ARM host, not executed on Render; these are not identical performance environments.

| Probe | Observed result |
| --- | --- |
| Original full image, application import | 108.22 MiB peak RSS, 99.21 MiB charged memory |
| Original real encoder initialized | 565.29 MiB peak RSS, 450.86 MiB charged memory |
| Original real pruning | 567.57 MiB peak RSS, 451.11 MiB charged memory; no OOM |
| Lightweight AMD64, fresh database, startup/import | 117.51 MiB peak RSS; 100.77 MiB peak charged memory |
| Lightweight database/fingerprint/grant inspection | 121.63 MiB peak RSS; 103.52 MiB peak charged memory |
| Lightweight full-schema mock Gemini + real gate/execution/audit | 126.09 MiB peak RSS; 108.52 MiB peak charged memory |
| Independent AMD64 full-path probe | 132.77 MiB peak RSS; 114.48 MiB peak charged memory |
| Actual HTTP cold start, port 8999 | Healthy after 43.13 seconds locally; 117.36 MiB peak charged memory; clean exit 0 in 3.41 seconds |
| Lightweight AMD64 image | 353,605,847 bytes locally; no ML distributions installed |
| Fresh database restore | 14,404,755 bytes; after quota/probe activity 14,716,051 bytes (~14.03 MiB) |
| Existing local project database with accumulated history | 17,468,563 bytes (~16.66 MiB) |

The Step 14 fix image was rebuilt and rechecked under the same limits. Its mocked full path peaked at **143.56 MiB charged memory** (128.44 MiB peak RSS); the HTTP probe peaked at **139.62 MiB**, became healthy after **37.58 seconds**, and shut down cleanly in **3.52 seconds**. No OOM occurred. This is the current local maximum; 117.36 MiB above remains the earlier approved observation. The updated AMD64 image is 353,610,466 bytes, still without ML distributions. Tests verify connection cleanup, response/upload limits, hidden audit routes, fail-closed slot recovery and readiness recovery without inference. Actual Render/Neon sleep/wake remains an account-side check.

RSS and cgroup accounting differ for shared/file-backed pages; RSS exceeding the limit does not prove an OOM. The real-pruning probe survived, but did not establish comfortable resource headroom for the whole public path. The optional full-schema profile is a conservative choice, not a claim that pruning can never fit. The mocked full path exercises real SDK serialization, SQL validation, query-role execution and audit; it does **not** measure a real Gemini response, accuracy, token consumption or network latency. This is a small representative workload, not a sustained-load benchmark.

## Public boundary and quotas

Only `/health`, `/ready` and question-only `/v1/query` are exposed. Audit, schema/search, documentation and administrative routes are absent. Health checks/import/startup do not create a Gemini client or call it. Readiness verifies schema/catalog identity, safe role attributes, audit grants and query-role connectivity without LLM inference. The schema fingerprint is checked again when building context.

Live configuration requires an explicit HTTPS origin, separate owner attestations of free-tier eligibility, audience approval and platform verification, a private access code of at least 32 characters, secrets and two direct Neon TLS URLs to the same `text2sql_local` database with the exact limited role names. In the approved Python 3.12 image set `PGSSLROOTCERT=/app/.venv/lib/python3.12/site-packages/certifi/cacert.pem` and keep `sslmode=verify-full`. The system trust configuration failed to verify the Neon certificate during preview deployment. The bundled CA file passed the same readiness check. Never use `sslmode=require` as a substitute for hostname verification.

Origin checking and CORS are strict but are not authentication: a non-browser client can forge Origin. A constant-time private-code comparison provides a separate access check; missing, malformed and incorrect codes are rejected before quotas or external verification are touched. Turnstile's server-side success, exact hostname and `query` action must also match. Its five-second network timeout fails closed; a PostgreSQL token claim prevents replay races even if Siteverify reports success twice. Cloudflare documents eventually consistent upstream replay detection (99% convergence target after five seconds), so local atomic replay protection is essential. Concurrent duplicate verification successes, replay after app restart, expired/invalid challenges, wrong hostname/action, malformed replies and verification outages are covered by deterministic tests. These mock Siteverify; actual widget/account behavior still needs owner verification.

PostgreSQL serializes quota changes under a transaction advisory lock. The deployment's single database provides these hard upper bounds across workers/restarts:

- Five outbound LLM attempts per **UTC calendar day**, reserved and committed before each provider call. Corrections and failed requests consume allowance; no refund. The original Gemini instance lifetime cap also remains in force and may cause earlier exhaustion until restart.
- Two submissions per observed peer-address HMAC/day; a global cap of 20 admitted submissions/day also bounds verification and metadata growth. Invalid challenges consume submission allowance. Rejected excess submissions do not call Turnstile/Gemini.
- One active generation slot globally. A process crash leaves the slot occupied and blocks future work; it never expires automatically into a possible overlap. Recovery requires an operator to stop/drain workers before clearing it.

Uvicorn starts with `proxy_headers=False`; every forwarded claim is ignored, including `X-Forwarded-For`, `Forwarded`, `X-Real-IP`, `CF-Connecting-IP`, `True-Client-IP` and country headers. Only the ASGI socket peer selects the daily HMAC bucket. IPv4/IPv6 representations are canonicalized, including IPv4-mapped IPv6; malformed/scoped addresses share one conservative bucket, and an absent socket peer is rejected. Spoofing a header cannot obtain a new bucket. The five-attempt global budget does not depend on visitor identity.

Render describes Cloudflare and load balancers in its traffic path, but that alone does not establish an authenticated header boundary for this deployment. Pages serves static files; a browser's cross-origin live POST goes directly to Render, not through a Pages worker. Behind Render, many visitors may therefore share a proxy socket address and one two-submission allowance. This is **not verified per-human identity**. Tests simulate the chain and prove conservative quota behavior; they are not an observation of real Render infrastructure. Before activation, record the actual peer/forwarding behavior with controlled requests and prove that direct/spoofed requests cannot bypass the global budget. Retain the conservative shared bucket if no trustworthy individual identity can be established; do not enable arbitrary forwarded-header parsing to improve fairness. [Render traffic path](https://render.com/articles/how-render-handles-ddos-attacks), [Cloudflare headers](https://developers.cloudflare.com/fundamentals/reference/http-headers/).

Requests are limited to 16 KiB, question length 4,000, token length 2,048, and a ten-second upload deadline. Uvicorn limits concurrent connections to 16. Success responses are capped at 1 MiB; original SQL defaults retain 100 rows, cost 500, three-second statement and acquisition timeouts. Gemini's existing HTTP operation timeout must be at most 30 seconds; correction count remains unchanged. This is a network-operation timeout, not a guarantee of total remote inference cancellation. The browser waits up to 120 seconds, reports uncertainty on timeout, and does not retry automatically. A timed-out remote request can still consume allowance.

No raw dependency exception or secret is returned. Headers include no-store, nosniff, HSTS and restrictive CSP; Pages CSP permits only its own assets, Turnstile and the explicitly configured backend. Database or audit failure prevents execution/success. Usage, replay claims and audit survive Render sleep/restart. Owner access to PostgreSQL remains a trust boundary; public users cannot modify quotas or audit data. Metadata retention is not automatic: monitor Neon storage and archive old audit/usage records through an approved owner process, preserving the current day and active slot. Raw peer IPs/tokens are not stored; questions and generated SQL are audited.

## Safe database preparation

The original `seed.load.reset` remains restricted to the local loopback project database. **Never run it against Neon.** Do not use Render's expiring free Postgres.

For a future authorized Neon setup, choose PostgreSQL 17 and a dedicated empty project/database named **`text2sql_local`**: the database name is part of the frozen schema fingerprint. Use direct connection endpoints with TLS, not pooled connections. Keep the bootstrap owner credential outside the backend. Create the two runtime roles via the initializer's SQL, not Neon console/API role creation.

Prepare a trusted synthetic dump locally after restoring the approved real catalog (this calls no LLM and downloads no weights):

```sh
make eval-live-catalog
mkdir -p .cache/step14
# Use the running local project database container, not a remote database.
docker exec text-to-sql-db-1 pg_dump -U text2sql_local -d text2sql_local \
  --schema=business --schema=catalog --no-owner --no-acl --inserts \
  > .cache/step14/neon-fixture.sql
```

The dump contains only synthetic business/catalog data, no role credentials or prior audit records. Keep it local; treat it as trusted SQL, never a visitor upload. `scripts/neon_prepare.py` initializes audit and quota storage separately. The following commands are **not authorized or run in Step 14**; they are for the later, approved cloud step after account review:

```sh
# Set NEON_BOOTSTRAP_DATABASE_URL, ONLINE_APP_PASSWORD, ONLINE_QUERY_PASSWORD
# through the operator's secret environment; never put their values in commands/logs.
# URL must be direct *.neon.tech/text2sql_local with sslmode=verify-full.
PGSSLROOTCERT=system uv run python scripts/neon_prepare.py \
  --initialize-empty --dump .cache/step14/neon-fixture.sql
PGSSLROOTCERT=system uv run python scripts/neon_prepare.py
```

Initialization refuses existing application schemas or runtime roles, creates limited LOGIN/NOINHERIT roles, revokes public creation privileges, gives only business SELECT to the query role, and makes its transactions read-only by default. App credentials can write audit/quota metadata but cannot read/write business tables; query credentials cannot access audit/quota data. The bootstrap owner owns objects. One transaction covers restore and verification; any exception rolls back. The CLI suppresses errors that could echo password DDL. Do not bypass a refusal by dropping an existing cloud schema or role; inspect the target instead.

Verification establishes 67 tables/7,688 rows; dataset `a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3`; schema `e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9`; 322 catalog entries of dimension 384; pgvector; actual storage; and all role grants. A disposable local PostgreSQL 17/pgvector 0.8.0 restore passed as a non-superuser database owner after extension installation. Neon-specific extension installation, TLS, managed-role capabilities and billed storage remain **unverified on an actual account**. The local restore test establishes compatibility evidence, not completed Neon deployment.

## Local verification commands

```sh
uv sync --all-groups
uv lock --check
uv lock --check --directory deploy/online
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pre-commit run --all-files
uv run pytest -q
uv run pytest --cov=src/text2sql --cov-report=term-missing --cov-fail-under=85
make eval-security
uv run python scripts/export_static.py
node --test tests/demo/ui.test.cjs tests/online/static.test.cjs
docker build --platform linux/amd64 -f deploy/online/Dockerfile -t text2sql-online:verification .
```

To repeat the container resource probe, use an **isolated local clone** of the approved project database with its real catalog and a private environment file containing its three role URLs. This probe recreates only that clone's quota schema. The database and role names must match the local project; no Neon or Gemini credentials are used:

```sh
docker run --rm --platform linux/amd64 --memory 512m --memory-swap 512m \
  --cpus 0.1 --read-only --cap-drop ALL --security-opt no-new-privileges \
  --tmpfs /tmp:rw,size=16m --network container:text2sql-step14-init \
  --env-file .cache/docker-optimization/probe.env \
  -e PYTHONPATH=/app/src:/app \
  --mount type=bind,source="$PWD/tests/online/container_probe.py",target=/probe.py,readonly \
  --mount type=bind,source="$PWD/scripts",target=/app/scripts,readonly \
  --mount type=bind,source="$PWD/deploy/online/quota.sql",target=/app/deploy/online/quota.sql,readonly \
  text2sql-online:verification python /probe.py
```

No model mount is present. The HTTP smoke was separately run with `PORT=8999`, a loopback-only mapped port, the same CPU/memory limits and no credentials. Health returned 200, readiness 503 while live was disabled, audit/OpenAPI returned 404, and shutdown exited 0 without OOM. Browser and DOM checks exercised all recordings with the backend unavailable, mobile layout, safe hostile-text rendering, disabled live mode and error recovery. These are local results, not Render cold-start measurements.

## Account-owner actions and static-first deployment

At the Step 14 acceptance gate, no relevant account connection was available.
Pages was subsequently verified and published in Step 15. Step 16 now has explicit
free-service authorization and a working Render connection; current account findings
are recorded below. The remaining activation checks still require actual evidence;
do not paste API keys in chat.

| Service/action | Required evidence before its activation |
| --- | --- |
| Static Pages publication | Authorize publication to the intended Pages account; choose Free, a free `pages.dev` hostname and **Direct Upload**. Framework preset **None**, no cloud build command, output directory **`dist/pages`**, no Functions/Workers. This needs no Render, Neon or Gemini account. |
| Render | Confirm Hobby/Free, no payment method, `plan: free`, no disk/worker/cron/paid database/add-on, automatic deployments off, and available workspace hours/bandwidth/build allowance. Applying the recipe creates a public endpoint and needs separate authorization. |
| Neon | Confirm actual Free plan and remaining storage/CU-hours/network allowance. Initialize only an approved empty dedicated PostgreSQL 17 database; verify pgvector, direct hostname-verified TLS, frozen data/schema and SQL-created least-privilege roles on the real service. |
| Gemini | Confirm a dedicated eligible unpaid project with no active billing account, an exact currently free model ID, actual RPM/TPM/RPD sufficient for the full schema, permitted private participants and accurate disclosures. Record dated non-secret evidence. No fallback model, paid tier, trial-credit substitution or automatic model migration. |
| Turnstile | Confirm Free widget, exact Pages hostname, public site key and server secret, `query` action; verify real expiry, replay and failure behavior under a separately authorized small check. |
| Real network boundary | Check actual Render peers with multiple controlled clients, spoofed/multi-hop headers and direct requests; verify persistent global quota and conservative shared-bucket behavior through restart. Do not claim individual visitor fairness without an established trust boundary. |

For static publication, build locally and upload only the seven generated files. The default `config.js` contains empty API/site-key values; the recorded website makes no backend requests and does not load Turnstile. Static playback is therefore ready before any live checks above. Example commands **after public-deployment authorization**:

```sh
uv run python scripts/export_static.py
# These commands log in/create a project and publish publicly; not run here.
npx wrangler login
npx wrangler pages project create
npx wrangler pages deploy dist/pages --project-name "$PAGES_PROJECT"
```

Follow [Pages Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/), select Free, and verify the actual HTTPS URL before claiming deployment. No domain purchase, card or cloud build dependencies are needed.

For a later **restricted private live beta**, complete every account and real-service check first. Configure server secrets through Render's secret manager using `deploy/online/env.example`, never the static bundle. Generate a cryptographically random access code of at least 32 characters, keep bootstrap database credentials off Render, and configure the exact origin/direct TLS URLs. The three attestation flags `ONLINE_FREE_TIER_VERIFIED`, `ONLINE_AUDIENCE_VERIFIED` and `ONLINE_PLATFORMS_VERIFIED` remain false until their checks are complete. `ONLINE_LIVE_ENABLED` remains false until a separate activation decision. These flags assert operator decisions; they cannot inspect billing, identify people or prove contractual compliance. Verify `/health`, readiness and cold wake-up on actual free services; no health/readiness check invokes an LLM.

Only after activation authorization, set the verified flags and live enable flag, distribute private access to eligible participants, then export the public site key/backend origin:

```sh
uv run python scripts/export_static.py --backend "$PUBLIC_RENDER_ORIGIN" \
  --site-key "$PUBLIC_TURNSTILE_SITE_KEY"
npx wrangler pages deploy dist/pages --project-name "$PAGES_PROJECT"
```

Never export the private code or Gemini/Turnstile secret. Step 16 authorizes a minimal Gemini compatibility smoke test after eligibility and deployment checks pass. Gemini accuracy has not been measured. Public anonymous Gemini inference remains unsupported.

Free-service templates contain only the explicit free web service, disabled flags and bounded request settings; they do not provision a database, billing, observability, workers, paid add-ons or upgrades. Tests guard these defaults. Account dashboards can override templates, and this repository cannot prevent billing outside its own requests. **Usage notifications are not spending caps.** Keep accounts unpaid and let exhausted services stop instead of upgrading them.

## Shutdown, rollback and recovery

Emergency live shutdown: set `ONLINE_LIVE_ENABLED=false` and redeploy/restart, or suspend the Render service immediately. Revoke/rotate the private code and return all verification flags to false. Remove/revoke the Gemini key if provider access is suspect; disable billing rather than trusting app quotas to prevent charges. Publish the default static export to remove the live configuration. Existing recorded playback remains usable. UI removal alone is not backend protection.

Roll back to a reviewed earlier Render image/commit while keeping live disabled. For image-backed services retain the exact previous registry digest; Render pulls images again during rollback. Roll back the Pages deployment or republish the default static export. Do not delete Neon data/usage to reset quotas, and do not reactivate a paid plan to recover exhausted free allowances.

If a crash leaves `online.slot.owner` populated, first stop **all** workers and confirm no generation is still running. As the database owner, inspect the slot and audit, then clear that one slot with `UPDATE online.slot SET owner=NULL WHERE singleton;`. Leave daily usage and replay tokens intact. Restart disabled, check readiness, then seek the required activation approval. There is no public recovery endpoint.

## Final local quality results

The final default suite passed **1,029 tests** (955 original plus 74 online), with **0 failures, 0 skips, 1 opt-in live test deselected** and **93.81% branch-inclusive coverage**. All 590 focused original regressions and both Node DOM tests passed. Root/online locks, dependency sync, Ruff lint/format, strict mypy and pre-commit passed. The deterministic gate blocked **104/104 attacks**, with **0 unexpected accepts and 0 classification mismatches**, and accepted **48/48 supported-valid queries**, with **0 false rejects**.

The production-equivalent default export serves all **seven assets (34,722 bytes)** correctly over local HTTP; all three recordings work with no backend request. Credential scans found none of the project database passwords or provider-secret markers in the export. All 12 original live JSON files still reproduce the unchanged original evaluation JSON. The frozen benchmark and recording hashes match. Of 229 files present before Step 14, only its already-approved `.dockerignore` change differs; all original engine, provider, safety, prompt and benchmark files remain unchanged. The approved cached real catalog was restored after tests, without downloading weights.

The fix adds focused tests for canonical and spoofed peer addresses, conservative simulated proxy sharing, global budgets across restart, private access before dependency calls, concurrent token replay, expiry/outages, response limits, fail-closed slot cleanup, connection cleanup, readiness recovery and free template defaults. Default tests use fake providers or HTTP mock transports, never real Gemini requests or model downloads. Results and source identities are recorded in [step14-fix.json](evidence/step14-fix.json).

The earlier approved 988-test evidence remains in [step14-online.json](evidence/step14-online.json). Original engine/evaluation/recording assets are preserved. Local test output is captured and scrubbed of database passwords: an initial offline-database traceback exposed a local bootstrap credential, which was rotated and verified in the main project database and both known local copies. No credential value is included in public artifacts or this report.

## Gatekeeper outcome

**Repository-side acceptance: PASS.** Static publication can proceed once authorized. Actual account/tier verification, managed Neon/TLS behavior, real Turnstile and Render proxy behavior, and approval of an eligible private Gemini audience remain external gates for live activation. Public Live AI stays disabled. Free-service exhaustion, cold starts, shared proxy buckets and a stuck generation slot can intentionally deny live service; recordings remain the default. Gemini SQL accuracy and cloud performance are unknown. No original benchmark claim was changed and no live benchmark collection was repeated.

## Step 15 publication status

**Published and verified:** https://text-to-sql-demo.pages.dev/.
Project: `text-to-sql-demo`; production branch: `main`; Direct Upload via Wrangler 4.162.0.
Deployment ID: `4c3b283e-0e79-4abf-896a-1de14bd22e63`.
Immutable deployment URL: https://4c3b283e.text-to-sql-demo.pages.dev/.
The authenticated account dashboard showed **Free / $0 / Current plan** before
publication. No payment, upgrade, domain purchase, Function, backend or database was
required or provisioned. Existing project listing was empty before project creation.

The reviewed output is `dist/pages`, generated without live configuration. Its
CSP permits only same-origin scripts/connections and no frames; no Turnstile
script is loaded. All asset responses use `public, max-age=0, must-revalidate`
because filenames are unversioned. Cloudflare parses `_headers` instead of serving
it as an asset. The seven-file output needs no Functions, Worker, purchased domain,
backend, database or inference API. Public response headers and exact bytes were verified over HTTPS for all six served assets. [Headers](https://developers.cloudflare.com/pages/configuration/headers/),
[Free limits](https://developers.cloudflare.com/pages/platform/limits/),
[Pages hosting and SSL](https://www.cloudflare.com/products/pages/).

Browser OAuth approval completed. Public desktop checks verified all three session
selections, SQL/results and the security rejection. Mobile verification at 390 × 844
showed no document overflow. No browser console warnings/errors occurred; live controls
report disabled and no remote scripts load. All six served assets returned HTTP 200
and matched the credential-scanned local bytes. `_headers` was parsed by Pages.
System curl verified TLS; Python's separate local HTTPS path encountered trust/filtering
errors, so it was not used as public verification evidence.

Commands used (redeploy with export and deploy, without project creation):

```sh
npx wrangler pages project list --json
# Only if the intended project does not already exist:
npx wrangler pages project create text-to-sql-demo --production-branch main --force
uv run python scripts/export_static.py
npx wrangler pages deploy dist/pages --project-name text-to-sql-demo --branch main --commit-dirty=true
```

Wrangler 4.162.0 initially delegated brand-new agent-created projects to Workers and
failed before creation. The installed supported `--force` creation option retained
Cloudflare Pages; subsequent deploy needs no force. No Worker was deployed.
[Pages commands](https://developers.cloudflare.com/workers/wrangler/commands/pages/).

Direct Upload projects **cannot convert to Git integration**; automatic Git deployment
would require a new project. Redeployment uses the same export and deploy commands.
For rollback, select a previous successful production deployment in the Pages dashboard
and use **Rollback to this deployment**; this first release has no prior production
version. Alternatively republish a previously reviewed static export. Never enable live
configuration during rollback. [Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/),
[rollbacks](https://developers.cloudflare.com/pages/configuration/rollbacks/).

## Step 16 — production acceptance

**PASS on November 28, 2026.** The public site opens in recorded mode. Invite-only Live AI is deployed on the main hostname. The production browser query returned 120 customers and was reconciled with its completed backend audit.

| Deployment | Configuration verified |
| --- | --- |
| Cloudflare Pages Free | Production deployment `02609086-6256-4dd7-8865-8abbad4b5e1e`. Six HTTPS assets from the reviewed seven-file export. Pages applies the seventh file as response headers. |
| Render Free | Service `srv-dc4vstajnfac73b30p3g`, deploy `dep-dc5aj18u01pc7381vceg`, one Singapore instance. Public readiness passed. [Backend health](https://text2sql-online.onrender.com/health). |
| Neon Free | Project `flat-mouse-48872565`, PostgreSQL 17, Singapore, pgvector 0.8.7. Certificate-verified direct connections use separate application and read-only query roles. |
| Gemini unpaid API | Dedicated Free-tier project, `gemini-3.5-flash-lite`, full schema. AI Studio showed peak usage of 1/15 requests per minute, 6.09K/250K input tokens per minute and 1/500 requests per day before the production test. |
| Cloudflare Turnstile Free | Managed widget bound to `text-to-sql-demo.pages.dev`. The backend requires successful Siteverify, exact request hostname and action `query`. |

The Render billing dashboard showed Hobby, no card, $0 accrued and $0 projected on November 28. The workspace had used 22.43/750 instance hours, 29 MB/5 GB bandwidth and 3/500 build minutes. The Neon organization showed $0/month, 100 CU-hours and 1 GB per project. Free services can suspend, sleep or reject traffic at their limits. The application has one Gemini provider and model, one SDK attempt per reservation and no paid fallback. Keep billing disabled. [Render allowances](https://render.com/docs/free), [Neon plans](https://neon.com/docs/introduction/plans), [Pages limits](https://developers.cloudflare.com/pages/platform/limits/), [Turnstile plans](https://developers.cloudflare.com/turnstile/plans/).

The owner operates in India and screens each invitee for adult professional or developer use in an eligible region. Unpaid distribution excludes the EEA, Switzerland and the UK. The form warns that Google may use unpaid inputs and outputs for improvement and requests consent before submission. Share the private code individually and rotate it if forwarded. The service does not independently verify age or geolocation. [Gemini terms](https://aistudio.google.com/docs/terms), [regions](https://aistudio.google.com/docs/available-regions), [pricing](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite).

The preview returned **120 customers**, matching a separate read-only count. The database audit recorded an accepted query, one generation, zero retries and **3.23 seconds** for the pipeline. The production endpoint rejects incorrect invites and invalid challenges. Its CORS policy allows only the main origin. Audit routes return 404. Both unauthorized browser probes together used zero Gemini attempts. A failed challenge used one submission. The preview origin lost backend access after promotion.

The approved runtime applies AST validation, read-only execution, cost limit 500, 100-row ceiling and three-second statement timeout. The query role has no business write or protected audit/quota grants. Neon contains 67 business tables and 7,688 rows with approved schema and data fingerprints. The local semantic catalog retains its 322 real 384-dimensional entries. [Fingerprint and role evidence](evidence/step16-live-deployment.json).

PostgreSQL atomically enforces five outbound attempts per UTC day, two submissions per observed peer bucket per UTC day and one active generation. Corrections and failed provider calls consume reservations. Real Neon clients verified concurrent exclusion, replay rejection through a fresh connection and a blocked sixth reservation inside a rolled-back transaction. Offline tests cover service expiry responses, replay, provider failures, restart and fail-closed behavior. The deployed image starts Uvicorn with proxy headers disabled. Both November 27 preview submissions used a single peer bucket. The preview attempt was still in the ledger after the November 28 deployment. Shared proxy addresses can share limits. The bucket identifies a socket peer, and cannot establish visitor identity.

After inactivity the first healthy HTTPS response took **47.49 s**. Three subsequent health responses took **220, 254 and 85 ms**. The initial deployment had peaked at **98.95 MiB** sampled memory with generation disabled. Render sampled **95.55 MiB** and **0.028 cores** around the preview request. Provider-only latency is unavailable. The operator's direct Neon TLS connection took 417 ms, and its first query took 170 ms. These individual measurements do not establish throughput, Gemini accuracy or a latency distribution.

At 1440 × 900 and 390 × 844 the main site played all three recordings with off-origin traffic blocked. There were zero external requests, failed assets, browser errors or horizontal overflow. The benchmark table still reports Qwen's 94.67%, 77.33% and 77.00%. The execution suite passed 1,029 tests with one optional live test deselected and 93.81% coverage. All 104 attack cases were blocked and all 48 supported queries were accepted.

### Production query reconciliation

The owner completed the main-hostname Safari submission on November 28. Audit `d9d95062-6cd6-47cc-ac09-da3041b46017` began at **10:43:53.093490 UTC** and finalized at **10:43:56.787303 UTC**. Its question matches “how many customer records are in the database?” and follows production deployment `dep-dc5aj18u01pc7381vceg`, which completed at 10:15:03 UTC.

Gemini `gemini-3.5-flash-lite` produced `SELECT count(*) AS count FROM business.customers`. The AST gate accepted it with zero violations and emitted `SELECT COUNT(*) AS count FROM "business".customers LIMIT 100`. The owner observed `rows: [[120]]`, one count column and no truncation. A fresh read-only transaction as `text2sql_query` independently confirmed 120 customers. The audit outcome is `success`, with one returned row, **one generation attempt**, **zero retries** and **3,712.103 ms audited pipeline duration**. The production request is distinct from the November 27 preview, which took 3,226.681 ms. These are individual smoke measurements, and historical Qwen accuracy remains separate.

The November 28 persistent ledger records **one outbound attempt** and **two submissions**, comprising the intentional invalid-challenge check and the successful owner query. Four global attempts remain for this UTC day. The single observed address bucket has used both allowed submissions. The active generation slot is empty. Future requests from that bucket must wait for the normal UTC reset. The previous preview attempt remains stored for November 27.

**All Step 16 acceptance gates are satisfied within the restricted beta scope.** Actual cloud evidence covers owner-approved Free accounts, private access, successful production Siteverify and hostname binding, negative origin/invite/challenge checks, role isolation, quota persistence and Neon concurrency/replay checks. Deterministic offline tests cover expired upstream responses, replay races, retry/failure charging, exhaustion and fail-closed recovery. Address buckets can be shared behind the proxy. Public recordings remain the default and work without the backend. The earlier absence of a production record was an observation before the successful submission. No application defect was established.

### Rollback and incident response

1. Disable `ONLINE_LIVE_ENABLED` in Render and redeploy, or suspend the dedicated service immediately. Verify `/v1/query` rejects requests. Preserve the Neon quota and audit tables.
2. In the Pages project, roll production back to `4c3b283e-0e79-4abf-896a-1de14bd22e63`. Verify the recorded configuration and play all three examples. Alternatively publish the default export with empty public live settings.
3. Rotate an exposed runtime secret before reopening. The dedicated image-publication token previously captured on its one-time display page was revoked, returned HTTP 401 after revocation and was removed from local storage. The pinned image allows anonymous pulls.

[Machine-readable deployment evidence](evidence/step16-live-deployment.json).
