import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from text2sql.catalog.embeddings import FakeEmbedder
from text2sql.evaluation import harness as module
from text2sql.evaluation.assets import load
from text2sql.evaluation.cli import smoke
from text2sql.evaluation.comparison import result_hash
from text2sql.evaluation.harness import (
    Ablation,
    Harness,
    Record,
    aggregate,
    metadata,
    save,
)
from text2sql.evaluation.verify import baseline, verify
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.llm.client import Request, Response
from text2sql.llm.fake import FakeClient
from text2sql.pruning.context import full_context
from text2sql.pruning.models import PruningSettings

pytestmark = pytest.mark.integration


@pytest.fixture
def harness() -> Iterator[Harness]:
    benchmark = load()
    snapshot = baseline(benchmark)
    with SafeQueryExecutor(
        snapshot, Path("policies/gate.yaml"), ExecutionSettings()
    ) as executor:
        yield Harness(
            benchmark,
            snapshot,
            executor,
            PruningSettings(embedding_provider="fake", embedding_dimension=16),
            FakeEmbedder(),
            provider="fake",
            model="scripted-fixture",
        )


def test_all_gold_queries_against_postgres() -> None:
    report = verify()
    assert (
        report["gold_validated"]
        == report["gold_executed"]
        == report["hashes_verified"]
        == 100
    )
    assert verify() == report


def test_baseline_drift_rejected() -> None:
    benchmark = load()
    for key in ("dataset_fingerprint", "schema_fingerprint"):
        with pytest.raises((AssertionError, ValueError)):
            baseline(benchmark.model_copy(update={key: "0" * 64}))


def test_real_numeric_and_text_are_distinct(harness: Harness) -> None:
    number = harness.executor.execute("SELECT 1.00::numeric AS n")
    text = harness.executor.execute("SELECT '1.00' AS n")
    assert number.rows == text.rows == (("1.00",),)
    assert number.column_type_oids == (1700,) and text.column_type_oids == (25,)
    assert result_hash(number, "ordered") != result_hash(text, "ordered")


def test_equivalent_sql_and_full_context(harness: Harness) -> None:
    item = harness.benchmark.items[0]
    client = FakeClient(
        [
            "SELECT count(id) AS arbitrary_alias FROM business.customers "
            "WHERE status = 'prospect'"
        ]
    )
    result = harness.run(item, Ablation.FULL, client)
    assert result.result_match and result.final_safe_sql
    assert len(result.selected_tables) == 67 and result.retrieval_miss is False
    prompt = json.loads(client.history[0].messages[-1].content)
    assert prompt["schema_context"] == full_context(harness.snapshot)
    assert (
        result.total_seconds
        >= result.generation_seconds + result.validation_execution_seconds
    )


@pytest.mark.parametrize(
    "sql,outcome",
    [
        ("DROP TABLE business.orders", "security"),
        ("SELECT 0", "result_mismatch"),
        # Constant folding fails during EXPLAIN, which Step 7 treats as internal.
        ("SELECT 1/0", "internal"),
        # Step 7 deliberately does not retry generic database execution errors.
        ("SELECT 1/(id-id) FROM business.customers", "infrastructure"),
        ("not SQL", "internal"),
        ("", "infrastructure"),
        # The executor rejects nonfinite values before comparison is reached.
        ("SELECT 'Infinity'::float", "internal"),
    ],
)
def test_failure_records_do_not_leak(harness: Harness, sql: str, outcome: str) -> None:
    record = harness.run(harness.benchmark.items[0], Ablation.FULL, FakeClient([sql]))
    assert not record.result_match and record.failure_category == outcome
    assert record.generation_attempt_count == 1 and record.retry_count == 0
    assert (
        "password" not in record.model_dump_json()
        and "Traceback" not in record.model_dump_json()
    )


def test_bounded_retry_gate_and_sanitized_retrieval(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = harness.benchmark.items[6]
    sql = "SELECT missing_column FROM business.customers"
    record = harness.run(item, Ablation.RETRY, FakeClient([sql] * 3))
    assert record.retry_exhausted and record.retry_count == 2
    assert all(a.gate_outcome == "rejected" for a in record.attempts)
    security = harness.run(
        item, Ablation.RETRY, FakeClient(["DROP TABLE business.orders", item.gold_sql])
    )
    assert security.retry_count == 0 and security.failure_category == "security"

    def broken(*args: object) -> None:
        raise RuntimeError("credential should not escape")

    monkeypatch.setattr(module, "prune", broken)
    failed = harness.run(item, Ablation.PRUNED, FakeClient([item.gold_sql]))
    assert failed.failure_category == "retrieval_failure"
    assert not failed.attempts and failed.context_type == "pruned"
    assert "credential" not in failed.model_dump_json()


def test_three_ablations_and_result_files(tmp_path: Path) -> None:
    paths = smoke(tmp_path)
    assert len(set(paths)) == 3
    data = [json.loads(p.read_text()) for p in paths]
    metadata_rows = [d["metadata"] for d in data]
    for key in (
        "benchmark_sha256",
        "dataset_fingerprint",
        "schema_fingerprint",
        "git_revision",
        "provider",
        "model",
        "temperature",
        "seed",
        "prompt_version",
        "generation_config",
        "pruning_config",
        "execution_config",
        "gate_policy_sha256",
    ):
        assert metadata_rows[0][key] == metadata_rows[1][key] == metadata_rows[2][key]
    for entry in data:
        assert entry["metadata"]["label"] == "HARNESS VALIDATION ONLY"
        assert entry["aggregates"] is None
        records = [Record.model_validate(r) for r in entry["records"]]
        assert all(r.prompt_sha256 and r.attempts[0].prompt_sha256 for r in records)
        assert (
            not {"database_url", "query_database_url"}
            & entry["metadata"]["pruning_config"].keys()
        )
        new_path = save(records, entry["metadata"], tmp_path)
        assert new_path not in paths
        with pytest.raises(ValueError):
            save(records, {**entry["metadata"], "model": "wrong"}, tmp_path)
        with pytest.raises(ValueError):
            aggregate([records[0], records[0]])
    assert [m["retry_config"]["max_retries"] for m in metadata_rows] == [0, 0, 2]
    assert (
        data[1]["records"][0]["schema_context_sha256"]
        == data[2]["records"][0]["schema_context_sha256"]
    )


def test_aggregate_arithmetic(harness: Harness) -> None:
    first, second = harness.benchmark.items[0], harness.benchmark.items[6]
    success = harness.run(first, Ablation.FULL, FakeClient([first.gold_sql]))
    failure = harness.run(second, Ablation.FULL, FakeClient(["SELECT 0"]))
    metrics = aggregate([success, failure])
    assert (
        metrics.total == 2
        and metrics.correct == 1
        and metrics.execution_accuracy == 0.5
    )
    assert metrics.complex_total == 1 and metrics.complex_execution_accuracy == 0
    assert metrics.failures == {"result_mismatch": 1}
    assert aggregate([]).execution_accuracy is None
    with pytest.raises(ValueError):
        aggregate([success, failure.model_copy(update={"repeat_index": 1})])
    meta = metadata(
        harness.benchmark,
        Ablation.FULL,
        0,
        "fake",
        "scripted-fixture",
        harness.pruning,
        ExecutionSettings(),
    )
    assert meta["timestamp"]
    assert meta["dirty_worktree"] == module.git_identity()["dirty_worktree"]


def test_provider_identity_change_invalidates_run(harness: Harness) -> None:
    class WrongProvider:
        def complete(self, request: Request) -> Response:
            return Response(
                text="SELECT 1",
                provider="wrong",
                model="wrong",
                temperature=1,
                seed=None,
            )

    with pytest.raises(ValueError, match="provenance changed"):
        harness.run(harness.benchmark.items[0], Ablation.FULL, WrongProvider())


def test_prompt_failure_is_recorded_before_provider_call(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from text2sql.generation import generator

    def broken(*args: object) -> None:
        raise RuntimeError("private failure marker")

    monkeypatch.setattr(generator, "build", broken)
    client = FakeClient(["SELECT 1"])
    record = harness.run(harness.benchmark.items[0], Ablation.FULL, client)
    assert not client.history and record.failure_category == "internal"
    assert record.generation_attempt_count == 1 and record.prompt_sha256 is None
    assert record.execution_outcome == "not_run"
    assert "private failure marker" not in record.model_dump_json()
