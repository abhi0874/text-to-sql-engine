# Post-optimization validation

**Status: PASS for targeted regression validation. Keep the optimized image.**

No image-induced correctness or local embedding/retrieval regression was confirmed. Live latency equivalence remains **INCONCLUSIVE**: the later optimized retry block was slower, while prompts were identical and completion lengths varied. This is not a claim of unchanged full-benchmark accuracy or production latency.

## Configuration and sample

Original: `sha256:10df18d9b60b867cf4ad88bff85695e31e39be7130288bca28435b5c19f478f2` (`text2sql-app:pre-cpu`).
Optimized: `sha256:f19aab22a8b211d421208546f17c649dc003461bf4522d9530ce04b5a9086499` (`text2sql-app:local`).

Both images ran Linux arm64 / Python 3.12.16 with a two-CPU quota and two embedding threads. Host: Apple M5 Pro, 48 GiB RAM; Docker VM: 18 logical CPUs, approximately 7.75 GiB RAM. The same local Ollama 0.40.14 service supplied `qwen3.8:latest`, digest `47951e4a666180bc2aedfc93c169472f2de783696fe196efbf063f5730ecf163`. Temperature 0; seed 42 sent and accepted; `sql-generation-v1`, `examples-v1`, unchanged correction prompt, gate, limits and bounded retry. An observation near collection end showed MLX, 100% GPU and a 32768 context on Ollama. This host-side provider is separate from either image’s Torch.

The [frozen selection](../eval/results/post_docker_optimization/selection.json) contains exactly 20 unique questions: six simple, fourteen complex, all four cross-domain questions, and ten historical retrieval-miss cases. Selection: all cross-domain; first simple and first complex multi-table ID per domain; fill remaining slots by descending historical retrieval-miss count, then ID. No correctness/pass filter was used.

Selection file SHA-256: `71e8428cecfe56d2773a4feed05ee3723cb59fd6f155aea2776b7eb849acb525`. It was frozen before generation and remained unchanged.

**120/120 planned observations completed**, plus exactly ten separately stored diagnostic observations (one additional pair for each of five affected question/ablation pairs). All runs were sequential. Order was original/optimized for full, optimized/original for pruned, original/optimized for retry. Other host services were left running.

## Secure transport and interruptions

Docker host-network access to host loopback was unavailable. A temporary HTTP relay listened only on container loopback and forwarded over Docker stdin/stdout to fixed host `127.0.0.1:11434`. Only version/tags GET and chat-completions POST were allowed; proxies and redirects were disabled. Production OllamaClient, its loopback restriction, request parameters and 60-second timeout were unchanged. Real embedding/retrieval and safe execution stayed inside each Docker runtime. The relay adds overhead to both generation measurements; no public network listener or host-side embedding substitution was used.

After 26 recorded observations the controller disappeared and Docker was stopped. Collection resumed by the recorded-ID prefix, preserving existing bytes. Any in-flight unrecorded request at shutdown cannot be accounted for; the next observation may include cold provider loading.

Optimized pruned/no-retry `enterprise-097` exceeded 60 seconds. The temporary controller’s error cleanup then stalled, causing infrastructure failures on `enterprise-098` and `enterprise-099`. These three records were recovered from Docker output and retained. Relay error handling was corrected without changing application code or timeouts. Original retry also timed out on 097; optimized retry timed out on 011 and 097. No timeout outcome was replaced.

## Primary accuracy — first observations only

| Ablation | Original correct /20 | Optimized correct /20 | Difference | Disagreements |
| --- | ---: | ---: | ---: | ---: |
| full-no-retry | 20 (100%) | 20 (100%) | +0 pp | 0 |
| pruned-no-retry | 10 (50%) | 8 (40%) | -10 pp | 2 |
| pruned-retry | 10 (50%) | 10 (50%) | +0 pp | 0 |

The two disagreements are pruned/no-retry 098 and 099: original correct, optimized infrastructure failure. Both were correct in both images in the diagnostic repeat. There were no optimized-correct/original-wrong pairs. 19 pairs had equal correctness but different final SQL text; 3 additional equal-correctness pairs differed in whether final SQL was available. Gold hashes and the frozen comparator, not textual SQL equality, determined correctness.

Failure categories (remaining observations are correct):
- full-no-retry: original `{}`; optimized `{}`.
- pruned-no-retry: original `{'result_mismatch': 10}`; optimized `{'result_mismatch': 9, 'infrastructure': 3}`.
- pruned-retry: original `{'result_mismatch': 8, 'internal': 1, 'infrastructure': 1}`; optimized `{'result_mismatch': 8, 'infrastructure': 2}`.

The original retry internal failure on 043 rejected a malformed generation response before SQL execution. No bounded correction was triggered in this sample; all retry counts were zero. Retry behavior is additionally covered by the deterministic tests.

## Diagnostic pairs — do not replace primary results

| Ablation / question | Original / optimized correctness | Original / optimized seconds | Original / optimized completion tokens |
| --- | --- | ---: | ---: |
| pruned-no-retry / enterprise-097 | False / False | 48.93 / 59.27 | 1771 / 2144 |
| pruned-no-retry / enterprise-098 | True / True | 5.04 / 9.01 | 232 / 389 |
| pruned-no-retry / enterprise-099 | True / True | 24.39 / 27.46 | 1064 / 1089 |
| pruned-retry / enterprise-011 | False / False | 43.07 / 53.47 | 1693 / 2198 |
| pruned-retry / enterprise-097 | False / False | 52.91 / 46.59 | 1834 / 1604 |

All five diagnostic pairs agree on correctness; there were no infrastructure failures in these repeats. Optimized retry 097 instead rejected a malformed generation response before execution; other wrong diagnostic results were gold-result mismatches. The slower 097/no-retry and 011/retry optimized responses had more completion tokens. Retry 097 was faster on the optimized image. Identical prompts with differing SQL/output lengths demonstrate provider variability despite the requested seed; they do not establish a Torch-induced change.

## Retrieval and local runtime

Real `sentence-transformers/all-MiniLM-L6-v2`, revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, dimension 384, CPU and unchanged normalization. Fresh probes found all 36 question vectors and 322 catalog vectors exactly equal; approved Step 3 rankings/decisions remained equal. All 60 primary pairs and all five diagnostic pairs have identical selected tables, schema-context hashes and initial prompt hashes. No fake embeddings were substituted. All 95 runtime source/asset files matched the same manifest in both images.

Warm 36-question embedding batches (nine per image): median **75.56 ms original / 76.63 ms optimized**, +1.42%. These probes use cached weights; they are not cold download/startup tests.

## Live latency

Seconds below; p95 uses linear interpolation at `(n−1)×0.95`, with 20 primary observations per image/ablation, including failures. The three relay-affected observations distort optimized pruned tails. Stage columns are medians.

| Ablation / image | Total p50 | Total p95 | Generation p50 | Context p50 | Validation/execution p50 |
| --- | ---: | ---: | ---: | ---: | ---: |
| full-no-retry / original | 17.7033 | 29.6038 | 17.6828 | 0.0029 | 0.0141 |
| full-no-retry / optimized | 17.4048 | 32.2378 | 17.3814 | 0.0028 | 0.0169 |
| pruned-no-retry / original | 13.8828 | 46.1837 | 13.8253 | 0.0451 | 0.0125 |
| pruned-no-retry / optimized | 14.7935 | 60.1126 | 14.7369 | 0.0442 | 0.0113 |
| pruned-retry / original | 13.0526 | 41.8355 | 12.9974 | 0.0446 | 0.0120 |
| pruned-retry / optimized | 20.3856 | 60.0511 | 20.3242 | 0.0453 | 0.0121 |

Optimized retry total p50 was **56.18% higher** (13.05 → 20.39 s), almost entirely in generation; retrieval p50 differed by about 0.7 ms. Full-schema p50 was slightly lower and pruned/no-retry p50 slightly higher. This observed slowdown is material enough to report, but cannot be causally assigned to image packaging from these sequential, variable-output samples. Short diagnostics show both directions of timing change and larger completions explaining several slower responses. No meaningful local CPU-stage regression was observed; stable live latency equivalence remains unproven. A controlled alternating, same-prompt provider timing study is appropriate before making a latency-equivalence claim.

Provider-reported token totals only (missing timeout usage is unknown, not zero):

| Ablation / image | Reports / attempts | Prompt tokens | Completion tokens |
| --- | ---: | ---: | ---: |
| full-no-retry / original | 20/20 | 109014 | 8798 |
| full-no-retry / optimized | 20/20 | 109014 | 9296 |
| pruned-no-retry / original | 20/20 | 13562 | 14246 |
| pruned-no-retry / optimized | 17/20 | 11623 | 11135 |
| pruned-retry / original | 19/20 | 12901 | 12356 |
| pruned-retry / optimized | 18/20 | 12162 | 12051 |

## Security, quality and evidence integrity

**955 passed, 0 failed, 0 skipped, 1 optional live test deselected; 93.59% coverage.** uv lock, Ruff lint/format, strict mypy and pre-commit passed. Targeted gate/security/execution/retry/provider/API/demo suite: 590 passed. Node DOM test: one passed. Deterministic gate: 104/104 attacks blocked, zero unexpected accepts/classification mismatches; 48/48 supported-valid accepted, zero false rejects. All observed execution boundaries were consistent; no unsafe execution was observed. No Gemini or live adversarial collection was invoked.

`make demo` and recorded replay returned 200 with generation disabled and DB unreachable; health/readiness correctly returned 503 in that condition. Frozen-source/evidence verification checked 206 pre-existing files, including all twelve Step 10 raw results. All were byte-identical. No production code, dependency, policy, question, gold, comparator, pruning, retry, prompt or recording was changed.

## Conclusion and limits

Keep the optimized image: no image-induced correctness regression was confirmed, affected correctness pairs recovered after relay repair, and real Linux embeddings/retrieval plus security/quality remain intact. This passes a **targeted regression check**, not a fresh full-benchmark claim or an unconditional performance-equivalence gate. If strict latency equivalence is required, that narrower claim remains open.

The sample deliberately overrepresents difficult/retrieval-miss questions, is small, has one planned observation per pair, and includes interruptions, provider timeouts and a repaired relay. Seeded generation still varied. The two primary disagreements and −10 pp pruned difference remain visible; diagnostic observations do not rewrite them. Original Step 10 headline metrics remain unchanged. No complete 900-observation reevaluation is justified by this evidence; require one for new headline accuracy claims or a later material unresolved correctness change.

Detailed records: [primary comparison](../eval/results/post_docker_optimization/comparison.json), [diagnostics](../eval/results/post_docker_optimization/diagnostic-summary.json), [configuration](../eval/results/post_docker_optimization/metadata.json), [quality](../eval/results/post_docker_optimization/quality.json). Raw JSONL is separated by image/ablation, with completion hashes; original and diagnostic records remain separate.
