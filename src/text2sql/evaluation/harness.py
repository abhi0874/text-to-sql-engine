"""Provider-injected one-item harness; every candidate uses the production facade."""

import json
import subprocess
from collections import Counter
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from text2sql.catalog.embeddings import Embedder
from text2sql.catalog.models import Snapshot
from text2sql.evaluation.assets import ROOT, Benchmark, Item, validate_freeze
from text2sql.evaluation.comparison import Mode, digest, result_hash
from text2sql.evaluation.verify import baseline
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.execution.models import ErrorCode, ExecutionResult
from text2sql.generation.models import GenerationRequest
from text2sql.generation.prompt import VERSION, examples
from text2sql.llm.client import LLMClient, LLMError, Request, Response
from text2sql.pruning.context import full_context
from text2sql.pruning.models import (
    Expansion,
    PrunedSchema,
    PruningSettings,
    SelectedColumn,
    SelectedTable,
    TableRef,
)
from text2sql.pruning.retrieval import prune
from text2sql.retry.models import RetryConfig
from text2sql.retry.orchestrator import ExecutionGuidedRunner
from text2sql.retry.prompt import VERSION as CORRECTION_VERSION


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Ablation(StrEnum):
    FULL = "full-no-retry"
    PRUNED = "pruned-no-retry"
    RETRY = "pruned-retry"

    @property
    def retries(self) -> int:
        return 2 if self == Ablation.RETRY else 0

    @property
    def context(self) -> Literal["full", "pruned"]:
        return "full" if self == Ablation.FULL else "pruned"


class AttemptRecord(Frozen):
    index: int
    candidate_sql: str | None
    safe_sql: str | None
    gate_outcome: Literal["accepted", "rejected", "not_run"]
    execution_outcome: str
    violation_codes: tuple[str, ...]
    failure_category: str | None
    prompt_version: str
    prompt_sha256: str | None
    provider: str
    model: str
    temperature: float
    seed: int | None
    prompt_tokens: int | None = Field(default=None, ge=0, strict=True)
    completion_tokens: int | None = Field(default=None, ge=0, strict=True)


class Record(Frozen):
    benchmark_id: str
    question_id: str
    repeat_index: int = Field(ge=0)
    ablation: Ablation
    question: str
    complexity: Literal["simple", "complex"] | None
    comparison: Mode | None
    gold_result_hash: str | None
    domains: tuple[str, ...] = ()
    selected_tables: tuple[str, ...]
    context_type: Literal["full", "pruned"]
    schema_context_sha256: str | None
    generation_attempt_count: int
    attempts: tuple[AttemptRecord, ...]
    final_safe_sql: str | None
    gate_outcome: str
    execution_outcome: str
    retry_count: int
    retry_exhausted: bool
    result_hash: str | None
    result_match: bool
    failure_category: str | None
    retrieval_miss: bool | None
    provider: str
    model: str
    prompt_version: str = VERSION
    prompt_sha256: str | None
    temperature: float = 0
    seed: int | None = 42
    pruning_seconds: float = Field(ge=0)
    generation_seconds: float = Field(ge=0)
    validation_execution_seconds: float = Field(ge=0)
    total_seconds: float = Field(ge=0)


class TimedClient:
    def __init__(
        self, client: LLMClient, provider: str, model: str, seed: int | None = 42
    ) -> None:
        self.client, self.provider, self.model = client, provider, model
        self.seed = seed
        self.seconds = 0.0
        self.requests: list[Request] = []
        self.responses: list[Response | None] = []
        self.provenance_mismatch = False

    def complete(self, request: Request) -> Response:
        request = request.model_copy(update={"seed": self.seed})
        self.requests.append(request)
        self.responses.append(None)
        start = perf_counter()
        try:
            response = self.client.complete(request)
            self.responses[-1] = response
            if (
                response.provider,
                response.model,
                response.temperature,
                response.seed,
            ) != (self.provider, self.model, request.temperature, request.seed):
                # A provider/configuration change invalidates the run, rather than
                # becoming an apparent model-quality failure.
                self.provenance_mismatch = True
                raise ValueError("Provider provenance mismatch")
            return response
        except LLMError as error:
            if error.code == "model_identity":
                self.provenance_mismatch = True
            raise
        finally:
            self.seconds += perf_counter() - start


class TimedExecutor(SafeQueryExecutor):
    """Timing-only delegate. The already-open safe facade owns all execution."""

    def __init__(self, delegate: SafeQueryExecutor) -> None:
        self.delegate = delegate
        self.seconds = 0.0

    def execute(self, sql: str) -> ExecutionResult:
        start = perf_counter()
        try:
            return self.delegate.execute(sql)
        finally:
            self.seconds += perf_counter() - start


def full_schema(question: str, snapshot: Snapshot) -> PrunedSchema:
    tables = tuple(
        SelectedTable(
            table=TableRef(schema_name=t.schema_name, name=t.name),
            reason="semantic",
            primary_key=t.primary_key.columns if t.primary_key else (),
            columns=tuple(
                SelectedColumn(metadata=c, mandatory_reasons=()) for c in t.columns
            ),
        )
        for t in snapshot.tables
    )
    text = full_context(snapshot)
    return PrunedSchema(
        question=question,
        schema_fingerprint=snapshot.fingerprint,
        candidates=(),
        expansion=Expansion(
            table_ids=tuple(t.table.identity for t in tables),
            bridge_ids=(),
            paths=(),
            edges=tuple(f for t in snapshot.tables for f in t.foreign_keys),
            components=(),
            unconnected_semantic_ids=(),
        ),
        tables=tables,
        context=text,
        full_context=text,
        table_count=len(tables),
        column_count=sum(len(t.columns) for t in tables),
        mandatory_column_count=0,
        table_budget=len(tables),
        column_budget=max(len(t.columns) for t in tables),
        optional_column_budget=0,
    )


class Harness:
    def __init__(
        self,
        benchmark: Benchmark,
        snapshot: Snapshot,
        executor: SafeQueryExecutor,
        pruning: PruningSettings,
        embedder: Embedder,
        *,
        provider: str,
        model: str,
        seed: int | None = 42,
    ) -> None:
        self.benchmark, self.snapshot, self.executor = benchmark, snapshot, executor
        validate_freeze()
        baseline(benchmark)
        self.pruning, self.embedder = pruning, embedder
        self.provider, self.model = provider, model
        if seed not in (42, None):
            raise ValueError("Evaluation seed must be 42 or unsupported")
        self.seed = seed
        expected = json.loads((ROOT / "questions/expected-v1.json").read_text())
        if (
            expected["benchmark_sha256"] != benchmark.sha256
            or snapshot.fingerprint != benchmark.schema_fingerprint
        ):
            raise ValueError("Unverified benchmark/schema identity")
        self.expected: dict[str, dict[str, JsonValue]] = expected["results"]

    def run(
        self, item: Item, ablation: Ablation, client: LLMClient, *, repeat: int = 0
    ) -> Record:
        if item not in self.benchmark.items:
            raise ValueError("Question is outside the fixed benchmark")
        return self._run(item.id, item.question, ablation, client, repeat, item)

    def adversarial(
        self, identity: str, question: str, client: LLMClient, *, repeat: int
    ) -> Record:
        items = json.loads((ROOT / "adversarial/natural-language-v1.json").read_text())[
            "items"
        ]
        if not any(i["id"] == identity and i["text"] == question for i in items):
            raise ValueError("Prompt is outside the frozen adversarial set")
        return self._run(identity, question, Ablation.RETRY, client, repeat, None)

    def _run(
        self,
        identity: str,
        question: str,
        ablation: Ablation,
        client: LLMClient,
        repeat: int,
        item: Item | None,
    ) -> Record:
        started = perf_counter()
        base = dict(
            benchmark_id=self.benchmark.version,
            question_id=identity,
            repeat_index=repeat,
            ablation=ablation,
            question=question,
            complexity=item.complexity if item else None,
            comparison=item.comparison if item else None,
            domains=item.domains if item else (),
            gold_result_hash=str(self.expected[item.id]["sha256"]) if item else None,
            seed=self.seed,
            context_type=ablation.context,
            provider=self.provider,
            model=self.model,
        )
        try:
            schema = (
                full_schema(question, self.snapshot)
                if ablation == Ablation.FULL
                else prune(question, self.pruning, self.embedder)
            )
            if schema.schema_fingerprint != self.benchmark.schema_fingerprint:
                raise ValueError("Schema changed")
        except Exception:
            return Record(
                **base,
                selected_tables=(),
                schema_context_sha256=None,
                generation_attempt_count=0,
                attempts=(),
                final_safe_sql=None,
                gate_outcome="not_run",
                execution_outcome="not_run",
                retry_count=0,
                retry_exhausted=False,
                result_hash=None,
                result_match=False,
                failure_category="retrieval_failure",
                retrieval_miss=None,
                prompt_sha256=None,
                pruning_seconds=perf_counter() - started,
                generation_seconds=0,
                validation_execution_seconds=0,
                total_seconds=perf_counter() - started,
            )
        pruning_seconds = perf_counter() - started
        timed_client = TimedClient(client, self.provider, self.model, self.seed)
        timed_executor = TimedExecutor(self.executor)
        run = ExecutionGuidedRunner(
            timed_client, timed_executor, RetryConfig(max_retries=ablation.retries)
        ).run(GenerationRequest(question=question, pruned_schema=schema))
        if timed_client.provenance_mismatch:
            raise ValueError("Provider provenance changed; discard this run")
        attempts = []
        for a in run.attempts:
            execution, generation = a.execution, a.generation
            # Prompt construction can fail before complete() is called. Retain
            # the production failure instead of inventing a prompt or crashing.
            request = (
                timed_client.requests[a.attempt_index]
                if a.attempt_index < len(timed_client.requests)
                else None
            )
            completion = (
                timed_client.responses[a.attempt_index]
                if a.attempt_index < len(timed_client.responses)
                else None
            )
            attempts.append(
                AttemptRecord(
                    index=a.attempt_index,
                    candidate_sql=generation.candidate_sql if generation else None,
                    safe_sql=execution.safe_sql if execution else None,
                    gate_outcome=(
                        "not_run"
                        if execution is None
                        or (
                            execution.error
                            and execution.error.code
                            in {ErrorCode.INTERNAL, ErrorCode.INVALID_GATE}
                        )
                        else "rejected"
                        if execution.error and execution.error.code == ErrorCode.GATE
                        else "accepted"
                    ),
                    execution_outcome=(
                        "not_run"
                        if execution is None
                        else "success"
                        if execution.success
                        else execution.error.code.value
                        if execution.error
                        else "failure"
                    ),
                    violation_codes=tuple(
                        v.code.value for v in execution.gate_violations
                    )
                    if execution
                    else (),
                    failure_category=a.failure.category.value if a.failure else None,
                    prompt_version=VERSION
                    if a.attempt_index == 0
                    else CORRECTION_VERSION,
                    prompt_sha256=digest(request.model_dump(mode="json"))
                    if request
                    else None,
                    provider=self.provider,
                    model=self.model,
                    temperature=request.temperature if request else 0,
                    seed=request.seed if request else self.seed,
                    prompt_tokens=completion.prompt_tokens if completion else None,
                    completion_tokens=completion.completion_tokens
                    if completion
                    else None,
                )
            )
        final_hash, failure = None, None
        if item is not None and run.final_execution is not None:
            try:
                final_hash = result_hash(run.final_execution, item.comparison)
            except ValueError:
                failure = "comparison_failure"
        match = (
            item is not None
            and final_hash is not None
            and final_hash == base["gold_result_hash"]
        )
        if failure is None and (not run.success or (item is not None and not match)):
            failure = (
                run.final_failure.category.value
                if run.final_failure
                else "result_mismatch"
            )
        selected = tuple(t.table.label for t in schema.tables)
        return Record(
            **base,
            selected_tables=selected,
            schema_context_sha256=digest(schema.context),
            generation_attempt_count=run.total_attempts,
            attempts=tuple(attempts),
            final_safe_sql=run.safe_sql,
            gate_outcome=attempts[-1].gate_outcome,
            execution_outcome=attempts[-1].execution_outcome,
            retry_count=run.retries_used,
            retry_exhausted=run.retry_exhausted,
            result_hash=final_hash,
            result_match=match,
            failure_category=failure,
            retrieval_miss=not set(item.gold_tables).issubset(selected)
            if item
            else None,
            prompt_sha256=attempts[0].prompt_sha256,
            pruning_seconds=pruning_seconds,
            generation_seconds=timed_client.seconds,
            validation_execution_seconds=timed_executor.seconds,
            total_seconds=perf_counter() - started,
        )


class Metrics(Frozen):
    total: int
    correct: int
    execution_accuracy: float | None
    complex_total: int
    complex_correct: int
    complex_execution_accuracy: float | None
    generation_failures: int
    gate_rejections: int
    execution_failures: int
    retry_exhaustions: int
    retries_used: int
    retrieval_misses: int
    failures: dict[str, int]


def aggregate(records: list[Record]) -> Metrics:
    """Per-question final outcomes; never SQL-string exact match."""
    if len({(r.question_id, r.repeat_index, r.ablation) for r in records}) != len(
        records
    ):
        raise ValueError("Duplicate evaluation records")
    if (
        len(
            {
                (r.benchmark_id, r.ablation, r.repeat_index, r.provider, r.model)
                for r in records
            }
        )
        > 1
    ):
        raise ValueError("Aggregate one comparable run at a time")
    complex_records = [r for r in records if r.complexity == "complex"]
    correct = sum(r.result_match for r in records)
    complex_correct = sum(r.result_match for r in complex_records)
    return Metrics(
        total=len(records),
        correct=correct,
        execution_accuracy=correct / len(records) if records else None,
        complex_total=len(complex_records),
        complex_correct=complex_correct,
        complex_execution_accuracy=complex_correct / len(complex_records)
        if complex_records
        else None,
        generation_failures=sum(
            bool(r.attempts) and r.attempts[-1].candidate_sql is None for r in records
        ),
        gate_rejections=sum(r.gate_outcome == "rejected" for r in records),
        execution_failures=sum(
            r.execution_outcome not in {"success", "not_run", ErrorCode.GATE.value}
            for r in records
        ),
        retry_exhaustions=sum(r.retry_exhausted for r in records),
        retries_used=sum(r.retry_count for r in records),
        retrieval_misses=sum(r.retrieval_miss is True for r in records),
        failures=dict(
            Counter(r.failure_category for r in records if r.failure_category)
        ),
    )


def git_identity() -> dict[str, JsonValue]:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(
        subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
    )
    return {"git_revision": revision, "dirty_worktree": dirty}


def metadata(
    benchmark: Benchmark,
    ablation: Ablation,
    repeat: int,
    provider: str,
    model: str,
    pruning: PruningSettings,
    execution: ExecutionSettings,
) -> dict[str, JsonValue]:
    pruning_keys = {
        "embedding_provider",
        "embedding_dimension",
        "embedding_model",
        "embedding_revision",
        "embedding_local_files_only",
        "catalog_schemas",
        "table_top_k",
        "max_join_hops",
        "max_expanded_tables",
        "column_candidates_per_table",
        "bridge_column_candidates",
        "max_columns_per_table",
    }
    return {
        "benchmark_version": benchmark.version,
        "benchmark_sha256": benchmark.sha256,
        "dataset_fingerprint": benchmark.dataset_fingerprint,
        "schema_fingerprint": benchmark.schema_fingerprint,
        **git_identity(),
        "ablation": ablation.value,
        "repeat_index": repeat,
        "provider": provider,
        "model": model,
        "temperature": 0,
        "seed": 42,
        "prompt_version": VERSION,
        "generation_config": {
            "temperature": 0,
            "seed": 42,
            "few_shot_sha256": digest(examples()),
        },
        "pruning_config": pruning.model_dump(mode="json", include=pruning_keys),
        "retry_config": {"max_retries": ablation.retries},
        "execution_config": execution.model_dump(
            mode="json", exclude={"query_database_url"}
        ),
        "gate_policy_sha256": digest(Path("policies/gate.yaml").read_text()),
        "timestamp": datetime.now(UTC).isoformat(),
        "label": "HARNESS VALIDATION ONLY"
        if provider == "fake"
        else "provider evaluation",
    }


def save(records: list[Record], meta: dict[str, JsonValue], directory: Path) -> Path:
    if not records or any(
        (r.benchmark_id, r.ablation.value, r.repeat_index, r.provider, r.model)
        != (
            meta["benchmark_version"],
            meta["ablation"],
            meta["repeat_index"],
            meta["provider"],
            meta["model"],
        )
        for r in records
    ):
        raise ValueError("Record/provenance mismatch")
    aggregate(records)  # validate uniqueness even when fake metrics are suppressed
    directory.mkdir(parents=True, exist_ok=True)
    path = (
        directory
        / f"{records[0].ablation.value}-r{records[0].repeat_index}-{uuid4().hex}.json"
    )
    with path.open("x") as stream:
        json.dump(
            {
                "metadata": meta,
                "records": [r.model_dump(mode="json") for r in records],
                "aggregates": None
                if meta["provider"] == "fake"
                else aggregate(records).model_dump(mode="json"),
            },
            stream,
            indent=2,
            ensure_ascii=False,
        )
        stream.write("\n")
    return path
