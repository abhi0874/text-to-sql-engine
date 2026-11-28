import json
import shutil
from pathlib import Path

import pytest

from tests.gate.corpus import VALID_SQL
from text2sql.catalog.models import Snapshot
from text2sql.evaluation import assets
from text2sql.evaluation.assets import Item, load, normalized, summary
from text2sql.evaluation.comparison import digest
from text2sql.evaluation.security import evaluate, natural_language
from text2sql.gate import validate


def test_asset_identities() -> None:
    benchmark = load()
    assert summary(benchmark)["questions"] == 100
    assert summary(benchmark)["complex"] == 64
    assert benchmark.sha256 == load().sha256
    assert normalized("  EXAMPLE, Question?! ") == "example question"
    expected = json.loads(Path("eval/questions/expected-v1.json").read_text())
    assert expected["benchmark_sha256"] == benchmark.sha256
    assert set(expected["results"]) == {i.id for i in benchmark.items}
    assert all(
        v["row_count"] > 0 and v["column_count"] > 0
        for v in expected["results"].values()
    )
    assert natural_language()["count"] == 32
    valid = json.loads(Path("eval/questions/supported-valid-v1.json").read_text())
    assert tuple(valid["sql"]) == VALID_SQL


@pytest.mark.parametrize("item", load().items, ids=lambda i: i.id)
def test_every_gold_passes_gate(item: Item, gate_snapshot: Snapshot) -> None:
    result = validate(item.gold_sql, gate_snapshot, Path("policies/gate.yaml"))
    assert result.accepted, result.violations
    assert set(result.referenced_tables) == set(item.gold_tables)


@pytest.mark.parametrize(
    "mutation",
    ["id", "question", "fewshot", "retrieval", "count", "complex", "tables", "order"],
)
def test_bad_assets_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    shutil.copytree("eval/questions", tmp_path / "questions")
    shutil.copytree("eval/benchmarks", tmp_path / "benchmarks")
    path = tmp_path / "questions/benchmark-v1.json"
    data = json.loads(path.read_text())
    if mutation in {"id", "question"}:
        data["items"][0][mutation] = data["items"][1][mutation]
    elif mutation == "fewshot":
        data["items"][0]["question"] = "Active CUSTOMERS?!"
    elif mutation == "retrieval":
        data["items"][0]["question"] = json.loads(
            Path("eval/benchmarks/retrieval-v1.json").read_text()
        )["items"][0]["question"]
    elif mutation == "count":
        data["items"].pop()
    elif mutation == "complex":
        for item in data["items"]:
            item["complexity"] = "simple"
            item["reasons"] = []
    elif mutation == "tables":
        data["items"][0]["gold_tables"] = []
    else:
        data["items"][0]["comparison"] = "ordered"
    path.write_text(json.dumps(data))
    monkeypatch.setattr(assets, "ROOT", tmp_path)
    with pytest.raises((ValueError, AssertionError)):
        load()


def test_gate_measurement_is_deterministic(
    gate_snapshot: Snapshot, tmp_path: Path
) -> None:
    path = tmp_path / "security.json"
    a = evaluate(gate_snapshot, path)
    b = evaluate(gate_snapshot, path)
    assert a == b
    assert a["total_attacks"] == a["blocked"] == 104
    assert (
        a["unexpected_accepts"]
        == a["classification_mismatches"]
        == a["false_rejects"]
        == 0
    )
    assert a["supported_valid_total"] == 48
    assert a["attack_sha256"] == digest(
        json.loads(Path("eval/adversarial/sql-attacks-v1.json").read_text())
    )
    data = json.loads(path.read_text())
    data["blocked"] = 0
    path.write_text(json.dumps(data))
    with pytest.raises((ValueError, AssertionError)):
        evaluate(gate_snapshot, path)


def test_frozen_expected_result_drift_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shutil.copytree("eval/questions", tmp_path / "questions")
    shutil.copytree("eval/benchmarks", tmp_path / "benchmarks")
    shutil.copytree("eval/adversarial", tmp_path / "adversarial")
    path = tmp_path / "questions/expected-v1.json"
    data = json.loads(path.read_text())
    data["results"]["enterprise-001"]["sha256"] = "0" * 64
    path.write_text(json.dumps(data))
    monkeypatch.setattr(assets, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="Asset drift"):
        load()


def test_sanitized_baseline_outage(monkeypatch: pytest.MonkeyPatch) -> None:
    import psycopg

    from text2sql.evaluation import verify

    def unavailable(*args: object, **kwargs: object) -> None:
        raise psycopg.OperationalError("credential-marker")

    monkeypatch.setattr(psycopg, "connect", unavailable)
    with pytest.raises(
        ValueError, match="Local benchmark database is unavailable"
    ) as error:
        verify.baseline(load())
    assert "credential-marker" not in str(error.value)
    assert error.value.__suppress_context__
