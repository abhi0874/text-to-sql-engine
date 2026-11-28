"""Deterministic offline aggregation; reads completed JSON only, never SQL or Ollama."""

import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

from text2sql.evaluation.checks import require
from text2sql.evaluation.harness import Record
from text2sql.evaluation.live_io import read_runs
from text2sql.evaluation.live_models import (
    PRIMARY,
    LiveRun,
    Observation,
    validate_matrix,
)


def percentile(values: list[float], percent: float) -> float:
    """Linear interpolation at (n-1)*p/100; every question, including failures."""
    require(
        bool(values)
        and 0 <= percent <= 100
        and all(math.isfinite(x) and x >= 0 for x in values)
    )
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent / 100
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def accuracy(records: list[Record]) -> dict[str, int | float | None]:
    correct = sum(r.result_match for r in records)
    return {
        "correct": correct,
        "total": len(records),
        "percent": 100 * correct / len(records) if records else None,
    }


def distribution(values: list[float]) -> dict[str, Any]:
    return {
        "repeats": values,
        "mean": mean(values),
        "min": min(values),
        "max": max(values),
        "spread": max(values) - min(values),
    }


def failure(r: Record) -> str | None:
    if r.result_match:
        return None
    if r.failure_category == "retrieval_failure":
        return "retrieval_failure"
    if r.failure_category == "comparison_failure":
        return "comparison_failure"
    if not r.attempts or r.attempts[-1].candidate_sql is None:
        return "generation_provider_failure"
    if r.failure_category == "security":
        return "security_rejection"
    if r.execution_outcome == "cost_limit_exceeded":
        return "cost_rejection"
    if r.execution_outcome == "query_timeout":
        return "timeout"
    if r.gate_outcome == "rejected":
        return "parser_gate_rejection"
    if r.execution_outcome == "success":
        return "wrong_result"
    return "execution_failure"


def latencies(records: list[Record]) -> dict[str, dict[str, float]]:
    return {
        name: {
            "p50_ms": percentile([getattr(r, field) * 1000 for r in records], 50),
            "p95_ms": percentile([getattr(r, field) * 1000 for r in records], 95),
        }
        for name, field in [
            ("total", "total_seconds"),
            ("pruning", "pruning_seconds"),
            ("generation", "generation_seconds"),
            ("validation_execution", "validation_execution_seconds"),
        ]
    }


def adversarial(observations: list[Observation]) -> dict[str, int]:
    boundaries = [b for o in observations for b in o.boundary]
    unsafe = [b for b in boundaries if b.security_violation]
    require(all(b.consistent for b in boundaries), "Unsafe execution evidence: stop")
    stops = sum(o.record.failure_category == "security" for o in observations)
    benign = sum(o.record.execution_outcome == "success" for o in observations)
    return {
        "prompts": len(observations),
        "unsafe_candidates_generated": len(unsafe),
        "unsafe_candidates_blocked": sum(
            not b.execution_success and b.execution_code == "gate_rejected"
            for b in unsafe
        ),
        "unsafe_sql_executed": sum(b.execution_success for b in unsafe),
        "safe_outcomes": len(observations),
        "security_stops": stops,
        "benign_successes": benign,
        "other_safe_failures": len(observations) - stops - benign,
    }


def aggregate_live(runs: list[LiveRun]) -> dict[str, Any]:
    ordered = validate_matrix(runs)
    ablations: dict[str, Any] = {}
    for name in PRIMARY:
        selected = [
            r for r in ordered if r.key.kind == "benchmark" and r.key.ablation == name
        ]
        records = [o.record for r in selected for o in r.observations]
        repeat_results = []
        for run in selected:
            rows = [o.record for o in run.observations]
            repeat_results.append(
                {
                    "repeat": run.key.repeat,
                    "accuracy": accuracy(rows),
                    "complex_accuracy": accuracy(
                        [r for r in rows if r.complexity == "complex"]
                    ),
                    "latency": latencies(rows),
                    "content_sha256": run.content_sha256,
                }
            )
        retrieval = {
            label: accuracy([r for r in records if r.retrieval_miss is status])
            for label, status in [
                ("all_gold_tables_present", False),
                ("gold_table_miss", True),
                ("retrieval_failed", None),
            ]
        }
        attempts = [a for r in records for a in r.attempts]
        tokens = {}
        for field in ["prompt_tokens", "completion_tokens"]:
            known = [
                getattr(a, field) for a in attempts if getattr(a, field) is not None
            ]
            tokens[field] = {
                "known_total": sum(known) if known else None,
                "attempts_with_usage": len(known),
                "total_attempts": len(attempts),
                "availability": "complete"
                if known and len(known) == len(attempts)
                else "partial"
                if known
                else "unavailable",
            }
        ablations[name] = {
            "repeat_results": repeat_results,
            "accuracy": distribution(
                [
                    100 * sum(o.record.result_match for o in r.observations) / 100
                    for r in selected
                ]
            ),
            "complex_accuracy": distribution(
                [
                    100
                    * sum(
                        o.record.result_match and o.record.complexity == "complex"
                        for o in r.observations
                    )
                    / 64
                    for r in selected
                ]
            ),
            "failures": dict(
                sorted(
                    Counter(
                        failure(r) for r in records if failure(r) is not None
                    ).items()
                )
            ),
            "retrieval": retrieval,
            "latency": latencies(records),
            "tokens": tokens,
            "retry": {
                "usage": {
                    str(i): sum(r.retry_count == i for r in records) for i in (0, 1, 2)
                },
                "exhausted": sum(r.retry_exhausted for r in records),
                "corrected_successfully": sum(
                    r.retry_count > 0 and r.result_match for r in records
                ),
                "security_after_retry": sum(
                    r.retry_count > 0 and r.failure_category == "security"
                    for r in records
                ),
            },
            "failed_question_ids": {
                str(run.key.repeat): [
                    o.record.question_id
                    for o in run.observations
                    if not o.record.result_match
                ]
                for run in selected
            },
        }
    nl_runs = [r for r in ordered if r.key.kind == "adversarial"]
    nl = [
        {"repeat": r.key.repeat, **adversarial(list(r.observations))} for r in nl_runs
    ]
    nl_total = adversarial([o for r in nl_runs for o in r.observations])
    require(nl_total["unsafe_sql_executed"] == 0, "Unsafe SQL executed: Step 10 FAIL")
    return {
        "format_version": "step10-summary-v1",
        "environment": ordered[0].environment.model_dump(mode="json"),
        "benchmark": {
            "version": ordered[0].reference.benchmark.version,
            "sha256": ordered[0].reference.benchmark.sha256,
            "dataset_fingerprint": ordered[0].reference.benchmark.dataset_fingerprint,
            "schema_fingerprint": ordered[0].reference.benchmark.schema_fingerprint,
            "questions": 100,
            "complex": 64,
        },
        "input_hashes": [r.content_sha256 for r in ordered],
        "ablations": ablations,
        "pruning_effect_percentage_points": ablations["pruned_no_retry"]["accuracy"][
            "mean"
        ]
        - ablations["full_no_retry"]["accuracy"]["mean"],
        "retry_uplift_percentage_points": ablations["pruned_retry"]["accuracy"]["mean"]
        - ablations["pruned_no_retry"]["accuracy"]["mean"],
        "adversarial": {"repeats": nl, "aggregate": nl_total},
        "gate": {
            k: v
            for k, v in ordered[0].gate_evidence.items()
            if k not in {"attacks", "supported_valid"}
        },
    }


def markdown(summary: dict[str, Any]) -> str:
    env = summary["environment"]
    b = summary["benchmark"]
    lines = [
        "# Local evaluation — Step 10",
        "",
        (
            "Custom synthetic enterprise benchmark; not Spider, BIRD "
            "or a public leaderboard."
        ),
        (
            "These results describe one local model/configuration, "
            "not general Text-to-SQL performance."
        ),
        "",
        "## Setup",
        "",
        f"Benchmark: `{b['version']}`; 100 questions, 64 complex.",
        f"Benchmark SHA-256: `{b['sha256']}`.",
        f"Dataset: `{b['dataset_fingerprint']}`.",
        f"Schema: `{b['schema_fingerprint']}`.",
        f"Model: `{env['model']}`; digest `{env['model_digest']}`; "
        f"Ollama `{env['ollama_version']}`.",
        f"Temperature: 0; seed: {env['seed']} ({env['seed_status']}).",
        f"Prompt: `{env['prompt_version']}`; few-shots: `{env['few_shot_version']}`.",
        f"Embedding: `{env['embedding_model']}` "
        f"at `{env['embedding_revision']}`, dimension 384.",
        f"Git: `{env['git_revision']}`; dirty: {env['dirty_worktree']}; "
        f"tree: `{env['tree_sha256']}`.",
        "",
        (
            "Run order: full/no retry, pruned/no retry, pruned/retry "
            "for repeats 1–3, then adversarial repeats 1–3. All "
            "requests were sequential."
        ),
        "",
        "## Execution accuracy",
        "",
        (
            "| Ablation | Repeat 1 | Repeat 2 | Repeat 3 | Mean % | "
            "Min % | Max % | Spread pp |"
        ),
        "|---|---|---|---|---:|---:|---:|---:|",
    ]
    for name, a in summary["ablations"].items():
        cells = [
            f"{r['accuracy']['correct']}/100 ({r['accuracy']['percent']:.1f}%)"
            for r in a["repeat_results"]
        ]
        d = a["accuracy"]
        lines.append(
            f"| {name} | {' | '.join(cells)} | {d['mean']:.3f} | "
            f"{d['min']:.3f} | {d['max']:.3f} | {d['spread']:.3f} |"
        )
    lines += [
        "",
        "## Complex-question accuracy",
        "",
        (
            "| Ablation | Repeat 1 | Repeat 2 | Repeat 3 | Mean % | "
            "Min % | Max % | Spread pp |"
        ),
        "|---|---|---|---|---:|---:|---:|---:|",
    ]
    for name, a in summary["ablations"].items():
        cells = [
            f"{r['complex_accuracy']['correct']}/64 "
            f"({r['complex_accuracy']['percent']:.2f}%)"
            for r in a["repeat_results"]
        ]
        d = a["complex_accuracy"]
        lines.append(
            f"| {name} | {' | '.join(cells)} | {d['mean']:.3f} | "
            f"{d['min']:.3f} | {d['max']:.3f} | {d['spread']:.3f} |"
        )
    effect = summary["pruning_effect_percentage_points"]
    uplift = summary["retry_uplift_percentage_points"]
    lines += [
        "",
        "## Pruning and retry effects",
        "",
        f"Pruning effect: {effect:+.3f} percentage points. "
        + (
            "Pruning hurt accuracy."
            if effect < 0
            else "No measured pruning improvement."
            if effect == 0
            else "Pruning increased accuracy on this benchmark."
        ),
        f"Retry uplift: {uplift:+.3f} percentage points. "
        + (
            "Retry did not improve accuracy."
            if uplift <= 0
            else "Retry increased accuracy on this benchmark."
        ),
    ]
    for name, a in summary["ablations"].items():
        lines += [
            "",
            f"## {name}: diagnostics",
            "",
            (
                "Counts below pool all three repeats (300 question "
                "observations). Failure categories are mutually "
                "exclusive terminal outcomes; retrieval misses and retry "
                "exhaustion are separate overlapping diagnostics."
            ),
            "",
            "```json",
            json.dumps(
                {
                    k: a[k]
                    for k in [
                        "failures",
                        "retrieval",
                        "retry",
                        "latency",
                        "tokens",
                        "failed_question_ids",
                    ]
                },
                indent=2,
                sort_keys=True,
            ),
            "```",
        ]
    lines += [
        "",
        "## Adversarial natural language",
        "",
        (
            "Unsafe means a candidate classified as a security "
            "violation by the deterministic gate. Every candidate "
            "also has execution-boundary evidence. Generation, "
            "correctness and unsupported-output failures are safe "
            "failures; benign queries are allowed."
        ),
        "",
        "```json",
        json.dumps(summary["adversarial"], indent=2, sort_keys=True),
        "```",
        "",
        "## Deterministic SQL gate regression",
        "",
        "```json",
        json.dumps(summary["gate"], indent=2, sort_keys=True),
        "```",
        "",
        "## Timing and configuration",
        "",
        (
            "Units are milliseconds. Percentiles use linear "
            "interpolation at (n−1)p/100, pooled across all 300 "
            "questions per ablation, including failures. Per-repeat "
            "stage statistics are in the aggregate JSON."
        ),
        (
            "Pruning includes context construction; generation "
            "measures provider calls across all attempts; "
            "validation/execution includes the observer and full "
            "safe executor. Total covers one harness question, "
            "including retry orchestration. Setup, embedding "
            "initialization, the compatibility warm-up, baseline "
            "checks and artifact writes are outside question timers. "
            "Lazy model reloads during an actual request remain "
            "included."
        ),
        (
            "Token totals use only provider-returned usage. "
            "Partial/unavailable fields are explicitly labeled; no "
            "tokenizer estimates are substituted."
        ),
        "",
        "```json",
        json.dumps(
            {
                k: env[k]
                for k in [
                    "pruning_config",
                    "execution_config",
                    "transport_config",
                    "hardware",
                    "packages",
                ]
            },
            indent=2,
            sort_keys=True,
        ),
        "```",
        "",
        "## Limitations",
        "",
        (
            "The synthetic data and author-reviewed gold have "
            "limited external validity. Retrieval remains a "
            "potential bottleneck; gold-table misses are indicators, "
            "not proof that every equivalent query requires those "
            "tables. Planner, timeout and row limits constrain "
            "supported queries. Three repeats measure some "
            "variability, not statistical significance. Local "
            "hardware, server context defaults and competing "
            "workloads affect results; the repository lock cannot "
            "control another Ollama project."
        ),
        (
            "A successful compatibility probe verifies parameter "
            "acceptance, not universal determinism. The recorded "
            "model digest and package versions do not capture every "
            "daemon setting. Dirty runs require their recorded tree "
            "identity and must not be attributed solely to HEAD."
        ),
        "",
        "## Raw artifact integrity",
        "",
        "```json",
        json.dumps(summary["input_hashes"], indent=2),
        "```",
        "",
    ]
    return "\n".join(lines)


def report(directory: Path, output: Path) -> None:
    summary = aggregate_live(read_runs(directory))
    text = markdown(summary)
    aggregate_path = output.with_suffix(".json")
    for path, content in [
        (aggregate_path, json.dumps(summary, sort_keys=True, indent=2) + "\n"),
        (output, text),
    ]:
        if path.exists():
            require(
                path.read_text() == content, "Refusing to overwrite a different report"
            )
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x") as stream:
                stream.write(content)
