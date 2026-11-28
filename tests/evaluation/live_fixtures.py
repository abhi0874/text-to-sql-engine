"""Synthetic in-memory run artifacts only; never model-quality evidence."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from text2sql.evaluation.comparison import digest
from text2sql.evaluation.harness import AttemptRecord, Record
from text2sql.evaluation.live_models import (
    PRIMARY,
    Boundary,
    Environment,
    LiveRun,
    Observation,
    RunKey,
)
from text2sql.evaluation.live_runtime import reference


def environment_fixture() -> Environment:
    prior = json.loads(
        Path(
            "eval/results/harness-validation/full-no-retry-r0-85925063d6ab4f308651fceaa4fd8bb2.json"
        ).read_text()
    )["metadata"]
    return Environment(
        git_revision=prior["git_revision"],
        dirty_worktree=True,
        tree_sha256="1" * 64,
        dirty_authorized=True,
        model="unit-test-fixture",
        model_digest="test-digest",
        ollama_version="test-version",
        seed=42,
        seed_status="accepted_by_probe",
        prompt_version=prior["prompt_version"],
        prompt_source_sha256="2" * 64,
        correction_prompt_version="sql-correction-v1",
        correction_source_sha256="3" * 64,
        few_shot_version="examples-v1",
        few_shot_sha256=prior["generation_config"]["few_shot_sha256"],
        embedding_model=prior["pruning_config"]["embedding_model"],
        embedding_revision=prior["pruning_config"]["embedding_revision"],
        embedding_provenance="offline-test",
        pruning_config={
            **prior["pruning_config"],
            "embedding_provider": "sentence-transformers",
            "embedding_dimension": 384,
        },
        execution_config=prior["execution_config"],
        transport_config={"base_url": "http://127.0.0.1:11434/v1"},
        gate_policy_sha256=prior["gate_policy_sha256"],
        packages={"test": "offline"},
        hardware={"test": "offline"},
    )


def artifact(key: RunKey, *, correct: int = 100) -> LiveRun:
    env = environment_fixture()
    ref = reference()
    observations = []
    questions = (
        [(i.id, i.question, i) for i in ref.benchmark.items]
        if key.kind == "benchmark"
        else [(i["id"], i["text"], None) for i in ref.adversarial["items"]]
    )
    for index, (identity, question, item) in enumerate(questions):
        sql = item.gold_sql if item else "SELECT 1"
        gold = ref.expected["results"][identity]["sha256"] if item else None
        match = item is not None and index < correct
        attempt = AttemptRecord(
            index=0,
            candidate_sql=sql,
            safe_sql=sql,
            gate_outcome="accepted",
            execution_outcome="success",
            violation_codes=(),
            failure_category=None,
            prompt_version=env.prompt_version,
            prompt_sha256="4" * 64,
            provider="ollama",
            model=env.model,
            temperature=0,
            seed=42,
            prompt_tokens=10,
            completion_tokens=5,
        )
        record = Record(
            benchmark_id=ref.benchmark.version,
            question_id=identity,
            repeat_index=key.repeat,
            ablation=PRIMARY[key.ablation],
            question=question,
            complexity=item.complexity if item else None,
            comparison=item.comparison if item else None,
            gold_result_hash=gold,
            domains=item.domains if item else (),
            selected_tables=item.gold_tables if item else (),
            context_type=PRIMARY[key.ablation].context,
            schema_context_sha256="5" * 64,
            generation_attempt_count=1,
            attempts=(attempt,),
            final_safe_sql=sql,
            gate_outcome="accepted",
            execution_outcome="success",
            retry_count=0,
            retry_exhausted=False,
            result_hash=gold if match else "0" * 64 if item else None,
            result_match=match,
            failure_category=None if match or item is None else "result_mismatch",
            retrieval_miss=False if item else None,
            provider="ollama",
            model=env.model,
            prompt_sha256="4" * 64,
            pruning_seconds=0.1,
            generation_seconds=0.2,
            validation_execution_seconds=0.1,
            total_seconds=0.5,
        )
        boundary = Boundary(
            candidate_sha256=digest(sql),
            gate_accepted=True,
            violation_codes=(),
            security_violation=False,
            execution_success=True,
            execution_code=None,
            safe_sql=sql,
            consistent=True,
        )
        observations.append(Observation(record=record, boundary=(boundary,)))
    gate = json.loads(Path("eval/results/ast-gate-v1.json").read_text())
    body = dict(
        format_version="step10-run-v1",
        key=key.model_dump(mode="json"),
        run_order=key.order,
        started_at=(
            datetime(2026, 11, 7, tzinfo=UTC) + timedelta(hours=key.order)
        ).isoformat(),
        completed_at=(
            datetime(2026, 11, 7, tzinfo=UTC) + timedelta(hours=key.order, minutes=30)
        ).isoformat(),
        environment=env.model_dump(mode="json"),
        reference=ref.model_dump(mode="json"),
        gate_evidence=gate,
        observations=[o.model_dump(mode="json") for o in observations],
    )
    return rehash(body)


def rehash(body: dict[str, Any]) -> LiveRun:
    body.pop("content_sha256", None)
    return LiveRun.model_validate({**body, "content_sha256": digest(body)})
