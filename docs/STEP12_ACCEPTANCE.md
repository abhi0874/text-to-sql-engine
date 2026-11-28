# Step 12 acceptance evidence

> Historical step evidence: status and future-work statements describe that step.
> See README and STEP13_ACCEPTANCE.md for the final repository state.

Status: PASS. Step 13 has not started.

## Optional provider and verified SDK

GeminiClient implements the existing LLMClient contract. The official
Google google-genai SDK is pinned to 3.0.0 and locked with uv. Installed Client,
HttpOptions, GenerateContentConfig and retry_args APIs were inspected against
https://googleapis.github.io/python-genai/ and https://github.com/googleapis/python-genai.

Default LLM_PROVIDER remains disabled. Explicit Gemini use requires server-side
LLM_PROVIDER=gemini plus exported GEMINI_API_KEY and GEMINI_MODEL. Gemini settings
read process environment, not credential files. Defaults: cap 5, ceiling 20,
timeout 30 seconds (maximum 120). There is no provider fallback or client-supplied
URL/key. Missing configuration yields provider_configuration_error at the adapter;
existing API failures remain sanitized provider_failed responses.

SDK HttpRetryOptions(attempts=1) includes the original request and permits no
retries. Redirects, environment proxies and automatic function calling are disabled.
The cap is locked across concurrent completions and Step 7 corrections. Runtime
caches one client across HTTP requests and closes it on shutdown. Failed/time-out
attempts consume a slot; local message-shape rejections do not. Each new instance
or worker has a separate allowance; this is not persistent account-level billing
control. Conservative reservation can consume a slot even if transport fails
before the server receives it.

Temperature and selected model provenance are retained. Seeds are omitted and
reported as null because support for the configured model was not live-verified.
Only leading system messages are supported; later ones fail rather than reorder.
The configured model identifier is not a claim about alias resolution.

## Evidence

37 offline Gemini tests passed. Real SDK serialization runs over MockTransport:
cap 1 permits one request, cap 2 permits two, and the next completion is locally
blocked; defaults/ceiling also tested. Step 7 corrections cannot exceed cap 2;
20 competing calls with cap 2 produce exactly two transport calls. HTTP 401/403,
429, 500/503, redirects and timeouts never trigger hidden retries. Empty, blocked,
malformed/tool responses fail safely. Sentinel keys are absent from public errors,
logs, repr, API responses and audit-safe output. Secret echo output is rejected.

The default test fixture blocks the real Gemini HTTPTransport. A dedicated test
constructs the configured client, reaches that guard and verifies zero socket
connections. This is application-level isolation, not a packet firewall. Offline
demo HTTP tests pass with Gemini configuration absent and SDK construction forbidden.
No real Gemini generation requests occurred.

Live Gemini smoke not run; GEMINI_API_KEY is not configured and is not required
for Step 12 acceptance. No live Gemini test/command was added. No Gemini benchmark,
accuracy or latency claims exist; Step 10 remains the qwen3.8:latest evaluation.

## Final quality and preservation

- Dedicated Gemini tests: 37 passed.
- Generation/retry/API/demo/security regressions: 325 passed.
- Full default suite: 955 passed, zero failed/skipped, one optional live_llm test
  deselected. Coverage suite: same totals; 93.59% production coverage.
- uv sync/lock, Ruff lint/format, strict mypy and all pre-commit hooks passed.
- All 12 Step 10 raw results and both generated evaluation reports unchanged.
- Frozen benchmark/gold/few-shot/adversarial validation passed.
- Step 11 recording bundle unchanged:
  96c793edf80d7928dee7cfd21385583efc20d4a88ba05fa2cb6ac628c198c956.
- Offline UI JavaScript selection/hostile-text tests still pass.

Database-dependent checks initially encountered a stopped Docker daemon. Starting
Docker Desktop and the existing project container restored them; no credential
changes, weakened tests or explicit database reset was used as a workaround.
Normal integration-test fixtures retain their approved local setup behavior.

## Later-step considerations

The SDK and its locked dependencies are installed with the project, while provider
use remains optional. CI must keep live calls disabled and retain the transport
guard. Future smoke work requires explicit opt-in, key/model configuration and a
one-request cap. Multiworker budgeting, durable spend controls, final distribution
and clean-clone checks are not implemented here. No secrets were committed and no
commit/push was performed.
