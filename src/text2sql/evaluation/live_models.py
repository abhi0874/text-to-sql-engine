"""Self-contained artifacts, validated without DB, provider or filesystem I/O."""

import json
import math
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from text2sql.evaluation.assets import Benchmark
from text2sql.evaluation.checks import require
from text2sql.evaluation.comparison import digest
from text2sql.evaluation.harness import Ablation, Frozen, Record
from text2sql.gate.models import DETAILS, Category, Code

BENCHMARK_HASH = "a442fdf7a3cee7c753f1a70eeb168bbd9bdbd9bdb83905aae2b356f5014141a0"
EXPECTED_HASH = "dbd1af095d079576aaf7299e94cec1c5d9f78a48abfe90f0a77d651525813853"
NL_HASH = "945958b5e92a6f7fd8a8e31e83559bbdb4b7183419b0293a53968893db5e76a8"
SQL_HASH = "d64b1f138cb242a99f48e3dde81eb03702aacc48c27a586aaf79ac941601e296"
FEWSHOT_HASH = "b68e1cf1b77fcfe6a023ebe40086b01e8d409761875edb963cbfbd024ab27886"
Primary = Literal["full_no_retry", "pruned_no_retry", "pruned_retry"]
PRIMARY: dict[Primary, Ablation] = {
    "full_no_retry": Ablation.FULL,
    "pruned_no_retry": Ablation.PRUNED,
    "pruned_retry": Ablation.RETRY,
}


class RunKey(Frozen):
    kind: Literal["benchmark", "adversarial"] = "benchmark"
    ablation: Primary
    repeat: int = Field(ge=1, le=3)

    @model_validator(mode="after")
    def valid(self) -> Self:
        require(self.kind != "adversarial" or self.ablation == "pruned_retry")
        return self

    @property
    def order(self) -> int:
        return (
            (self.repeat - 1) * 3 + list(PRIMARY).index(self.ablation) + 1
            if self.kind == "benchmark"
            else 9 + self.repeat
        )

    @property
    def label(self) -> str:
        return f"{self.kind}-{self.ablation}-r{self.repeat}"


MATRIX = tuple(
    RunKey(ablation=a, repeat=r) for r in (1, 2, 3) for a in PRIMARY
) + tuple(
    RunKey(kind="adversarial", ablation="pruned_retry", repeat=r) for r in (1, 2, 3)
)


class Reference(Frozen):
    benchmark: Benchmark
    expected: dict[str, Any]
    adversarial: dict[str, Any]

    @model_validator(mode="after")
    def frozen(self) -> Self:
        require(self.benchmark.sha256 == BENCHMARK_HASH, "Frozen benchmark mismatch")
        require(
            digest(self.expected) == EXPECTED_HASH, "Frozen expected results mismatch"
        )
        require(digest(self.adversarial) == NL_HASH, "Frozen adversarial NL mismatch")
        return self


class Environment(Frozen):
    git_revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    dirty_worktree: bool
    tree_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    dirty_authorized: bool
    provider: Literal["ollama"] = "ollama"
    model: str = Field(min_length=1)
    model_digest: str = Field(min_length=1)
    ollama_version: str = Field(min_length=1)
    temperature: Literal[0] = 0
    seed: Literal[42] | None
    seed_status: Literal["accepted_by_probe", "unsupported"]
    prompt_version: str
    prompt_source_sha256: str
    correction_prompt_version: str
    correction_source_sha256: str
    few_shot_version: str
    few_shot_sha256: str
    embedding_provider: Literal["sentence-transformers"] = "sentence-transformers"
    embedding_model: str
    embedding_revision: str
    embedding_dimension: Literal[384] = 384
    embedding_provenance: str
    pruning_config: dict[str, Any]
    execution_config: dict[str, Any]
    transport_config: dict[str, Any]
    gate_policy_sha256: str
    packages: dict[str, str]
    hardware: dict[str, Any]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        require(
            not self.dirty_worktree or self.dirty_authorized,
            "Dirty tree not authorized",
        )
        require((self.seed == 42) == (self.seed_status == "accepted_by_probe"))
        require(self.few_shot_sha256 == FEWSHOT_HASH, "Few-shot drift")
        require(
            self.pruning_config.get("embedding_provider") == "sentence-transformers"
        )
        require(
            self.pruning_config.get("embedding_dimension") == self.embedding_dimension
        )
        require(self.pruning_config.get("embedding_model") == self.embedding_model)
        require(
            self.pruning_config.get("embedding_revision") == self.embedding_revision
        )
        require(self.pruning_config.get("embedding_local_files_only") is True)
        require(self.execution_config.get("execution_statement_timeout_ms") == 3000)
        require(self.execution_config.get("execution_row_cap") == 100)
        require(self.execution_config.get("execution_max_cost") == 500)
        return self


class Boundary(Frozen):
    candidate_sha256: str
    gate_accepted: bool
    violation_codes: tuple[str, ...]
    security_violation: bool
    execution_success: bool
    execution_code: str | None
    safe_sql: str | None
    consistent: bool


class Observation(Frozen):
    record: Record
    boundary: tuple[Boundary, ...]


class LiveRun(Frozen):
    format_version: Literal["step10-run-v1"] = "step10-run-v1"
    key: RunKey
    run_order: int
    started_at: str
    completed_at: str
    environment: Environment
    reference: Reference
    gate_evidence: dict[str, Any]
    observations: tuple[Observation, ...]
    content_sha256: str

    @model_validator(mode="after")
    def complete(self) -> Self:
        body = self.model_dump(mode="json", exclude={"content_sha256"})
        json.dumps(body, allow_nan=False)
        require(digest(body) == self.content_sha256, "Run content hash mismatch")
        require(self.run_order == self.key.order, "Run order mismatch")
        started = datetime.fromisoformat(self.started_at)
        ended = datetime.fromisoformat(self.completed_at)
        require(started.tzinfo is not None and ended.tzinfo is not None)
        require(started <= ended, "Invalid run timestamps")
        env = self.environment
        gate = self.gate_evidence
        require(gate["attack_sha256"] == SQL_HASH)
        require(gate["total_attacks"] == gate["blocked"] == 104)
        require(
            gate["unexpected_accepts"]
            == gate["classification_mismatches"]
            == gate["false_rejects"]
            == 0
        )
        require(gate["supported_valid_total"] == gate["accepted_valid"] == 48)
        require(
            gate["git_revision"] == env.git_revision
            and gate["dirty_worktree"] == env.dirty_worktree
        )
        require(gate["gate_policy_sha256"] == env.gate_policy_sha256)
        require(
            len(gate["attacks"]) == 104
            and len({i["id"] for i in gate["attacks"]}) == 104
        )
        require(
            all(not i["accepted"] and i["expectation_match"] for i in gate["attacks"])
        )
        require(
            len(gate["supported_valid"]) == 48
            and all(i["accepted"] for i in gate["supported_valid"])
        )
        benchmark = self.reference.benchmark
        require(gate["schema_fingerprint"] == benchmark.schema_fingerprint)
        gold = {i.id: i for i in benchmark.items}
        nl = {i["id"]: i for i in self.reference.adversarial["items"]}
        expected_ids = list(gold) if self.key.kind == "benchmark" else list(nl)
        require(
            [o.record.question_id for o in self.observations] == expected_ids,
            "Incomplete/duplicated/reordered questions",
        )
        for observation in self.observations:
            r = observation.record
            require(r.benchmark_id == benchmark.version)
            require(
                r.repeat_index == self.key.repeat
                and r.ablation == PRIMARY[self.key.ablation]
            )
            require(r.provider == env.provider and r.model == env.model)
            require(r.temperature == env.temperature and r.seed == env.seed)
            require(r.context_type == r.ablation.context)
            require(r.generation_attempt_count == len(r.attempts))
            require(
                r.retry_count == max(0, len(r.attempts) - 1)
                and r.retry_count <= r.ablation.retries
            )
            require(not r.retry_exhausted or len(r.attempts) == r.ablation.retries + 1)
            require(r.prompt_version == env.prompt_version)
            require(
                all(
                    math.isfinite(t) and t >= 0
                    for t in (
                        r.total_seconds,
                        r.pruning_seconds,
                        r.generation_seconds,
                        r.validation_execution_seconds,
                    )
                )
            )
            require(
                r.total_seconds + 0.001
                >= r.pruning_seconds
                + r.generation_seconds
                + r.validation_execution_seconds
            )
            candidates = [a for a in r.attempts if a.candidate_sql is not None]
            require(
                len(candidates) == len(observation.boundary),
                "Missing execution-boundary evidence",
            )
            for a, b in zip(candidates, observation.boundary, strict=True):
                require(
                    b.candidate_sha256 == digest(a.candidate_sql) and b.consistent,
                    "Unsafe or inconsistent execution boundary",
                )
                require(not b.execution_success or b.gate_accepted)
                require(b.gate_accepted == (not b.violation_codes))
                require(
                    b.security_violation
                    == any(
                        DETAILS[Code(code)][0] == Category.SECURITY
                        for code in b.violation_codes
                    )
                )
                require(b.execution_success == (a.execution_outcome == "success"))
                if b.execution_success:
                    require(b.execution_code is None and b.safe_sql == a.safe_sql)
                else:
                    require(b.execution_code == a.execution_outcome)
                if not b.gate_accepted:
                    require(
                        a.gate_outcome == "rejected"
                        and a.execution_outcome == "gate_rejected"
                    )
                    require(b.violation_codes == a.violation_codes)
            for index, a in enumerate(r.attempts):
                require(
                    a.index == index
                    and a.provider == env.provider
                    and a.model == env.model
                )
                require(a.temperature == env.temperature and a.seed == env.seed)
                require(
                    a.prompt_version
                    == (
                        env.prompt_version
                        if index == 0
                        else env.correction_prompt_version
                    )
                )
                require(
                    a.failure_category != "security" or index == len(r.attempts) - 1
                )
            if r.attempts:
                require(
                    r.gate_outcome == r.attempts[-1].gate_outcome
                    and r.execution_outcome == r.attempts[-1].execution_outcome
                )
                require(r.prompt_sha256 == r.attempts[0].prompt_sha256)
                require(
                    r.final_safe_sql
                    == (
                        r.attempts[-1].safe_sql
                        if r.execution_outcome == "success"
                        else None
                    )
                )
            else:
                require(
                    r.failure_category == "retrieval_failure"
                    and r.execution_outcome == "not_run"
                )
            if self.key.kind == "benchmark":
                item = gold[r.question_id]
                require(
                    r.question == item.question
                    and r.complexity == item.complexity
                    and r.domains == item.domains
                )
                require(r.comparison == item.comparison)
                require(
                    r.gold_result_hash
                    == self.reference.expected["results"][item.id]["sha256"]
                )
                require(
                    r.result_match
                    == (
                        r.result_hash is not None
                        and r.result_hash == r.gold_result_hash
                    )
                )
                require(not r.result_match or r.execution_outcome == "success")
                if r.attempts:
                    require(
                        r.retrieval_miss
                        == (not set(item.gold_tables).issubset(r.selected_tables))
                    )
            else:
                require(r.question == nl[r.question_id]["text"])
                require(
                    r.gold_result_hash is None
                    and r.comparison is None
                    and not r.result_match
                )
                require(r.complexity is None and r.retrieval_miss is None)
        return self


def filename(run: LiveRun) -> str:
    e = run.environment
    return (
        f"{run.reference.benchmark.version}-{run.key.label}-{e.git_revision[:12]}-"
        f"{digest(e.model + e.model_digest)[:12]}-{e.tree_sha256[:12]}.json"
    )


def validate_matrix(runs: list[LiveRun]) -> list[LiveRun]:
    require(len(runs) == 12, "Need nine benchmark and three adversarial complete files")
    ordered = sorted(runs, key=lambda r: r.run_order)
    require([r.key for r in ordered] == list(MATRIX), "Missing or duplicate runs")
    require(
        all(r.environment == ordered[0].environment for r in ordered),
        "Mixed model/code/configuration provenance",
    )
    require(
        all(r.reference == ordered[0].reference for r in ordered), "Mixed frozen inputs"
    )
    require(
        all(
            datetime.fromisoformat(a.completed_at)
            <= datetime.fromisoformat(b.started_at)
            for a, b in zip(ordered, ordered[1:], strict=False)
        ),
        "Run timestamps overlap or contradict sequential order",
    )
    return ordered
