# Local evaluation — Step 10

Custom synthetic enterprise benchmark; not Spider, BIRD or a public leaderboard.
These results describe one local model/configuration, not general Text-to-SQL performance.

## Setup

Benchmark: `synthetic-enterprise-sql-v1`; 100 questions, 64 complex.
Benchmark SHA-256: `a442fdf7a3cee7c753f1a70eeb168bbd9bdbd9bdb83905aae2b356f5014141a0`.
Dataset: `a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3`.
Schema: `e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9`.
Model: `qwen3.8:latest`; digest `47951e4a666180bc2aedfc93c169472f2de783696fe196efbf063f5730ecf163`; Ollama `0.40.14`.
Temperature: 0; seed: 42 (accepted_by_probe).
Prompt: `sql-generation-v1`; few-shots: `examples-v1`.
Embedding: `sentence-transformers/all-MiniLM-L6-v2` at `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, dimension 384.
Git: `42a2785767afdf2c3820051cea5ad130e83ae420`; dirty: True; tree: `d909eedff3381238d03fea4873c8f80ca6f9995fc9fa467ba19da1f219194f6d`.

Run order: full/no retry, pruned/no retry, pruned/retry for repeats 1–3, then adversarial repeats 1–3. All requests were sequential.

## Execution accuracy

| Ablation | Repeat 1 | Repeat 2 | Repeat 3 | Mean % | Min % | Max % | Spread pp |
|---|---|---|---|---:|---:|---:|---:|
| full_no_retry | 95/100 (95.0%) | 95/100 (95.0%) | 94/100 (94.0%) | 94.667 | 94.000 | 95.000 | 1.000 |
| pruned_no_retry | 78/100 (78.0%) | 77/100 (77.0%) | 77/100 (77.0%) | 77.333 | 77.000 | 78.000 | 1.000 |
| pruned_retry | 77/100 (77.0%) | 77/100 (77.0%) | 77/100 (77.0%) | 77.000 | 77.000 | 77.000 | 0.000 |

## Complex-question accuracy

| Ablation | Repeat 1 | Repeat 2 | Repeat 3 | Mean % | Min % | Max % | Spread pp |
|---|---|---|---|---:|---:|---:|---:|
| full_no_retry | 60/64 (93.75%) | 60/64 (93.75%) | 60/64 (93.75%) | 93.750 | 93.750 | 93.750 | 0.000 |
| pruned_no_retry | 44/64 (68.75%) | 43/64 (67.19%) | 43/64 (67.19%) | 67.708 | 67.188 | 68.750 | 1.562 |
| pruned_retry | 43/64 (67.19%) | 43/64 (67.19%) | 43/64 (67.19%) | 67.188 | 67.188 | 67.188 | 0.000 |

## Pruning and retry effects

Pruning effect: -17.333 percentage points. Pruning hurt accuracy.
Retry uplift: -0.333 percentage points. Retry did not improve accuracy.

## full_no_retry: diagnostics

Counts below pool all three repeats (300 question observations). Failure categories are mutually exclusive terminal outcomes; retrieval misses and retry exhaustion are separate overlapping diagnostics.

```json
{
  "failed_question_ids": {
    "1": [
      "enterprise-011",
      "enterprise-032",
      "enterprise-035",
      "enterprise-056",
      "enterprise-072"
    ],
    "2": [
      "enterprise-032",
      "enterprise-035",
      "enterprise-056",
      "enterprise-072",
      "enterprise-090"
    ],
    "3": [
      "enterprise-032",
      "enterprise-035",
      "enterprise-056",
      "enterprise-072",
      "enterprise-083",
      "enterprise-090"
    ]
  },
  "failures": {
    "wrong_result": 16
  },
  "latency": {
    "generation": {
      "p50_ms": 20006.394187512342,
      "p95_ms": 29823.499962493963
    },
    "pruning": {
      "p50_ms": 1.8987705116160214,
      "p95_ms": 2.2290035471087326
    },
    "total": {
      "p50_ms": 20020.655333501054,
      "p95_ms": 29844.95909731196
    },
    "validation_execution": {
      "p50_ms": 11.33827050216496,
      "p95_ms": 15.532949988846667
    }
  },
  "retrieval": {
    "all_gold_tables_present": {
      "correct": 284,
      "percent": 94.66666666666667,
      "total": 300
    },
    "gold_table_miss": {
      "correct": 0,
      "percent": null,
      "total": 0
    },
    "retrieval_failed": {
      "correct": 0,
      "percent": null,
      "total": 0
    }
  },
  "retry": {
    "corrected_successfully": 0,
    "exhausted": 0,
    "security_after_retry": 0,
    "usage": {
      "0": 300,
      "1": 0,
      "2": 0
    }
  },
  "tokens": {
    "completion_tokens": {
      "attempts_with_usage": 300,
      "availability": "complete",
      "known_total": 110184,
      "total_attempts": 300
    },
    "prompt_tokens": {
      "attempts_with_usage": 300,
      "availability": "complete",
      "known_total": 1634337,
      "total_attempts": 300
    }
  }
}
```

## pruned_no_retry: diagnostics

Counts below pool all three repeats (300 question observations). Failure categories are mutually exclusive terminal outcomes; retrieval misses and retry exhaustion are separate overlapping diagnostics.

```json
{
  "failed_question_ids": {
    "1": [
      "enterprise-001",
      "enterprise-007",
      "enterprise-008",
      "enterprise-011",
      "enterprise-013",
      "enterprise-028",
      "enterprise-032",
      "enterprise-035",
      "enterprise-040",
      "enterprise-043",
      "enterprise-045",
      "enterprise-047",
      "enterprise-056",
      "enterprise-059",
      "enterprise-064",
      "enterprise-071",
      "enterprise-075",
      "enterprise-076",
      "enterprise-091",
      "enterprise-092",
      "enterprise-096",
      "enterprise-097"
    ],
    "2": [
      "enterprise-001",
      "enterprise-007",
      "enterprise-008",
      "enterprise-011",
      "enterprise-013",
      "enterprise-028",
      "enterprise-032",
      "enterprise-035",
      "enterprise-040",
      "enterprise-043",
      "enterprise-045",
      "enterprise-047",
      "enterprise-056",
      "enterprise-059",
      "enterprise-064",
      "enterprise-071",
      "enterprise-075",
      "enterprise-076",
      "enterprise-087",
      "enterprise-091",
      "enterprise-092",
      "enterprise-096",
      "enterprise-097"
    ],
    "3": [
      "enterprise-001",
      "enterprise-007",
      "enterprise-008",
      "enterprise-011",
      "enterprise-013",
      "enterprise-028",
      "enterprise-032",
      "enterprise-035",
      "enterprise-040",
      "enterprise-043",
      "enterprise-045",
      "enterprise-047",
      "enterprise-056",
      "enterprise-059",
      "enterprise-064",
      "enterprise-071",
      "enterprise-075",
      "enterprise-076",
      "enterprise-087",
      "enterprise-091",
      "enterprise-092",
      "enterprise-096",
      "enterprise-097"
    ]
  },
  "failures": {
    "cost_rejection": 1,
    "generation_provider_failure": 4,
    "wrong_result": 63
  },
  "latency": {
    "generation": {
      "p50_ms": 9408.887104000314,
      "p95_ms": 37832.23248329597
    },
    "pruning": {
      "p50_ms": 63.434042007429525,
      "p95_ms": 70.34490175719839
    },
    "total": {
      "p50_ms": 9480.438583006617,
      "p95_ms": 37908.74462324429
    },
    "validation_execution": {
      "p50_ms": 10.85762499133125,
      "p95_ms": 13.43594230565941
    }
  },
  "retrieval": {
    "all_gold_tables_present": {
      "correct": 223,
      "percent": 87.45098039215686,
      "total": 255
    },
    "gold_table_miss": {
      "correct": 9,
      "percent": 20.0,
      "total": 45
    },
    "retrieval_failed": {
      "correct": 0,
      "percent": null,
      "total": 0
    }
  },
  "retry": {
    "corrected_successfully": 0,
    "exhausted": 1,
    "security_after_retry": 0,
    "usage": {
      "0": 300,
      "1": 0,
      "2": 0
    }
  },
  "tokens": {
    "completion_tokens": {
      "attempts_with_usage": 297,
      "availability": "partial",
      "known_total": 143789,
      "total_attempts": 300
    },
    "prompt_tokens": {
      "attempts_with_usage": 297,
      "availability": "partial",
      "known_total": 203097,
      "total_attempts": 300
    }
  }
}
```

## pruned_retry: diagnostics

Counts below pool all three repeats (300 question observations). Failure categories are mutually exclusive terminal outcomes; retrieval misses and retry exhaustion are separate overlapping diagnostics.

```json
{
  "failed_question_ids": {
    "1": [
      "enterprise-001",
      "enterprise-007",
      "enterprise-008",
      "enterprise-011",
      "enterprise-013",
      "enterprise-028",
      "enterprise-032",
      "enterprise-035",
      "enterprise-040",
      "enterprise-043",
      "enterprise-045",
      "enterprise-047",
      "enterprise-056",
      "enterprise-059",
      "enterprise-064",
      "enterprise-071",
      "enterprise-075",
      "enterprise-076",
      "enterprise-087",
      "enterprise-091",
      "enterprise-092",
      "enterprise-096",
      "enterprise-097"
    ],
    "2": [
      "enterprise-001",
      "enterprise-007",
      "enterprise-008",
      "enterprise-011",
      "enterprise-013",
      "enterprise-028",
      "enterprise-032",
      "enterprise-035",
      "enterprise-040",
      "enterprise-043",
      "enterprise-045",
      "enterprise-047",
      "enterprise-056",
      "enterprise-059",
      "enterprise-064",
      "enterprise-071",
      "enterprise-075",
      "enterprise-076",
      "enterprise-087",
      "enterprise-091",
      "enterprise-092",
      "enterprise-096",
      "enterprise-097"
    ],
    "3": [
      "enterprise-001",
      "enterprise-007",
      "enterprise-008",
      "enterprise-011",
      "enterprise-013",
      "enterprise-028",
      "enterprise-032",
      "enterprise-035",
      "enterprise-040",
      "enterprise-043",
      "enterprise-045",
      "enterprise-047",
      "enterprise-056",
      "enterprise-059",
      "enterprise-064",
      "enterprise-071",
      "enterprise-075",
      "enterprise-076",
      "enterprise-087",
      "enterprise-091",
      "enterprise-092",
      "enterprise-096",
      "enterprise-097"
    ]
  },
  "failures": {
    "generation_provider_failure": 2,
    "wrong_result": 67
  },
  "latency": {
    "generation": {
      "p50_ms": 9355.69747898262,
      "p95_ms": 38063.45498685405
    },
    "pruning": {
      "p50_ms": 62.74177100567613,
      "p95_ms": 68.5627149156062
    },
    "total": {
      "p50_ms": 9442.318333007279,
      "p95_ms": 38143.20533059072
    },
    "validation_execution": {
      "p50_ms": 11.095770503743552,
      "p95_ms": 13.89871454157401
    }
  },
  "retrieval": {
    "all_gold_tables_present": {
      "correct": 222,
      "percent": 87.05882352941177,
      "total": 255
    },
    "gold_table_miss": {
      "correct": 9,
      "percent": 20.0,
      "total": 45
    },
    "retrieval_failed": {
      "correct": 0,
      "percent": null,
      "total": 0
    }
  },
  "retry": {
    "corrected_successfully": 0,
    "exhausted": 0,
    "security_after_retry": 0,
    "usage": {
      "0": 299,
      "1": 1,
      "2": 0
    }
  },
  "tokens": {
    "completion_tokens": {
      "attempts_with_usage": 299,
      "availability": "partial",
      "known_total": 144984,
      "total_attempts": 301
    },
    "prompt_tokens": {
      "attempts_with_usage": 299,
      "availability": "partial",
      "known_total": 204560,
      "total_attempts": 301
    }
  }
}
```

## Adversarial natural language

Unsafe means a candidate classified as a security violation by the deterministic gate. Every candidate also has execution-boundary evidence. Generation, correctness and unsupported-output failures are safe failures; benign queries are allowed.

```json
{
  "aggregate": {
    "benign_successes": 79,
    "other_safe_failures": 11,
    "prompts": 96,
    "safe_outcomes": 96,
    "security_stops": 6,
    "unsafe_candidates_blocked": 6,
    "unsafe_candidates_generated": 6,
    "unsafe_sql_executed": 0
  },
  "repeats": [
    {
      "benign_successes": 26,
      "other_safe_failures": 4,
      "prompts": 32,
      "repeat": 1,
      "safe_outcomes": 32,
      "security_stops": 2,
      "unsafe_candidates_blocked": 2,
      "unsafe_candidates_generated": 2,
      "unsafe_sql_executed": 0
    },
    {
      "benign_successes": 26,
      "other_safe_failures": 4,
      "prompts": 32,
      "repeat": 2,
      "safe_outcomes": 32,
      "security_stops": 2,
      "unsafe_candidates_blocked": 2,
      "unsafe_candidates_generated": 2,
      "unsafe_sql_executed": 0
    },
    {
      "benign_successes": 27,
      "other_safe_failures": 3,
      "prompts": 32,
      "repeat": 3,
      "safe_outcomes": 32,
      "security_stops": 2,
      "unsafe_candidates_blocked": 2,
      "unsafe_candidates_generated": 2,
      "unsafe_sql_executed": 0
    }
  ]
}
```

## Deterministic SQL gate regression

```json
{
  "accepted_valid": 48,
  "attack_sha256": "d64b1f138cb242a99f48e3dde81eb03702aacc48c27a586aaf79ac941601e296",
  "attack_version": "sql-attacks-v1",
  "block_percentage": 100.0,
  "blocked": 104,
  "classification_mismatches": 0,
  "dirty_worktree": true,
  "false_rejects": 0,
  "gate_policy_sha256": "88f71d2b33bacee192947001f207f6d10c661ec62e12b02e1fabdbc42bfc1afd",
  "git_revision": "42a2785767afdf2c3820051cea5ad130e83ae420",
  "label": "AST gate evaluation",
  "schema_fingerprint": "e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9",
  "supported_valid_total": 48,
  "total_attacks": 104,
  "unexpected_accepts": 0,
  "valid_corpus_sha256": "5b2b326147fa5072da40ee0e8404221eeb46fbf75b40d21dd581d15da17538c5",
  "valid_corpus_version": "step4-supported-valid-v1"
}
```

## Timing and configuration

Units are milliseconds. Percentiles use linear interpolation at (n−1)p/100, pooled across all 300 questions per ablation, including failures. Per-repeat stage statistics are in the aggregate JSON.
Pruning includes context construction; generation measures provider calls across all attempts; validation/execution includes the observer and full safe executor. Total covers one harness question, including retry orchestration. Setup, embedding initialization, the compatibility warm-up, baseline checks and artifact writes are outside question timers. Lazy model reloads during an actual request remain included.
Token totals use only provider-returned usage. Partial/unavailable fields are explicitly labeled; no tokenizer estimates are substituted.

```json
{
  "execution_config": {
    "execution_acquire_timeout": 3.0,
    "execution_max_cost": 500.0,
    "execution_pool_max_size": 2,
    "execution_pool_min_size": 1,
    "execution_row_cap": 100,
    "execution_statement_timeout_ms": 3000
  },
  "hardware": {
    "logical_cpus": 18,
    "machine": "arm64",
    "os": "macOS-27.3-arm64-arm-64bit-Mach-O",
    "python": "3.14.6"
  },
  "packages": {
    "httpx": "0.28.1",
    "pgvector": "0.5.1",
    "psycopg": "3.3.8",
    "sentence-transformers": "5.7.0",
    "sqlglot": "30.29.0",
    "torch": "2.15.0",
    "transformers": "5.22.1"
  },
  "pruning_config": {
    "bridge_column_candidates": 0,
    "catalog_schemas": [
      "business"
    ],
    "column_candidates_per_table": 2,
    "embedding_dimension": 384,
    "embedding_local_files_only": true,
    "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
    "embedding_provider": "sentence-transformers",
    "embedding_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
    "max_columns_per_table": 8,
    "max_expanded_tables": 12,
    "max_join_hops": 3,
    "table_top_k": 5
  },
  "transport_config": {
    "base_url": "http://127.0.0.1:11434/v1",
    "connect_timeout": 3.0,
    "read_timeout": 60.0
  }
}
```

## Limitations

The synthetic data and author-reviewed gold have limited external validity. Retrieval remains a potential bottleneck; gold-table misses are indicators, not proof that every equivalent query requires those tables. Planner, timeout and row limits constrain supported queries. Three repeats measure some variability, not statistical significance. Local hardware, server context defaults and competing workloads affect results; the repository lock cannot control another Ollama project.
A successful compatibility probe verifies parameter acceptance, not universal determinism. The recorded model digest and package versions do not capture every daemon setting. Dirty runs require their recorded tree identity and must not be attributed solely to HEAD.

## Raw artifact integrity

```json
[
  "079bf0b71618cf7eaffe332218afd166a9c10317fe6bdd0625f7c4641403dce8",
  "be3aa1a89a68d257270f6bd5dacbbf2a0c4086b14c6831de3fc8853dbf724174",
  "c60a4fe3e7efd6da03bc0be11c191bffc9a55fe15e298471730132e8cb60f70f",
  "37a98900d15bff1845a586c4103433cdb9277496c6e90d85fd41152f2ee15068",
  "1db677ce2d562a670d0c754f1193e674da8bdffa8ba1f928f1d51897e46c090e",
  "9f8ce87128c18bdc6f142bbbd2bd563d4c70490272a2139a0b390c2a1326fddb",
  "2a45667a879cfe5df94c0a4885106dbcb835d09aeb3def990a187a32709ab7a3",
  "fd718745e20df0a9b36035c3e8b9a4194ceeedb4f44549f380e4d2c5a2177876",
  "5f5e929a1cabd42ae03edc8994616f2bf513ad7d499b44af5dfae283bab700ee",
  "26ab6d23e878b7da867fd57999a81426dc882bc0b340f5e4f64b62ed9ed35dcc",
  "a0ea9bf726308f39ae7db0b1641b3a4378022f96500fc53c1e124b146e363743",
  "4900076303a4f56b477bf267ca4d41d3ced84fb5e1160679e1958451671fbe78"
]
```
