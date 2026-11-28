# Limitations and interpretation

- **Benchmark:** a custom synthetic enterprise fixture, author/executor-reviewed
  gold SQL and frozen result hashes. It is not Spider/BIRD, independently graded
  public data or a leaderboard. One local model and three repeats do not establish
  general accuracy. There are 100 unique questions, not 900 unique questions.
- **Retrieval:** pruning lost 17.33 percentage points of accuracy. Each pruned
  configuration missed a required table in 45/300 observations. FK expansion and
  column pruning do not guarantee that the needed context survives.
- **Retry:** measured uplift was −0.33 pp, with zero successful corrections and
  only one retry used. Wrong-result executions usually return no correctable error.
  Generation correctness still depends on model, context and question semantics.
- **Latency:** local hardware, caches, model and provider matter. Pruning reduced
  median latency but increased p95; no universal speedup is claimed.
- **SQL surface:** the fail-closed gate deliberately excludes DDL/DML, recursive
  CTEs, LATERAL/table-valued sources, named windows, system/internal schemas,
  unreviewed functions/casts, unconstrained joins and unsupported AST constructs.
  Some valid PostgreSQL statements, parenthesized roots and whole-row references
  reject. The 48-query supported-valid corpus is not exhaustive SQL compatibility.
- **Resources:** planner estimates do not eliminate abuse. Statement/pool/provider
  timeouts are not an end-to-end request deadline. A row cap bounds rows, not
  arbitrary cell bytes, scan work, memory or aggregate size. There is no global
  rate limit, concurrency admission controller or server resource quota.
- **Authorization/privacy:** no authentication or row-level business authorization
  is implemented. Audit endpoints expose questions and SQL; the service must remain
  local until suitable access controls exist. Audit rows have no automatic retention
  or recovery worker, and finalization failures may leave incomplete records.
- **Trusted environment:** schema snapshots, policy, local code, recordings and
  PostgreSQL built-ins/owner remain trusted. Hashes detect drift, not replacement
  of both content and manifest. Read-only role permissions alone do not hide all
  system catalogs or make every callable function safe; the gate remains mandatory.
- **Gemini:** optional, disabled by default, and never evaluated live here. The
  5-request default / 20 maximum cap is per provider instance, not account-wide or
  durable across workers/restarts. Errors consume slots; token/billing budgets are
  not enforced. Seeds are omitted; live model compatibility remains unverified.
- **Distribution:** host replay requires installed dependencies and validated
  configuration, but no reachable DB/provider. The container includes sizeable ML
  libraries, not weights. Standalone wheels alone do not ship repository-relative
  UI/policy/recording assets; use the repository or supplied Dockerfile.
- **Ollama networking:** loopback-only validation is retained. Host-side live use is
  documented; Compose is intentionally an offline demo/API dependency workflow,
  not a tunnel to host Ollama. No model tag is hardcoded in runtime configuration.
- **Evidence availability:** raw Step 10 run JSON remains local and ignored. The
  packaged aggregate, report, gate result and frozen assets support inspection;
  independently regenerating the official live report requires the original twelve
  JSON files. Later packaging must not be attributed to the earlier measured tree.
- **Media/CI:** the GIF captures offline replay, not live model behavior. HTTP,
  browser-free DOM and actual browser capture checks are distinct evidence. Hosted
  GitHub Actions execution can only be confirmed after publication; local macOS
  quality checks and Linux container smoke do not constitute a hosted green badge.
