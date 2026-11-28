from pathlib import Path

import pytest

from tests.evaluation.live_fixtures import artifact, rehash
from text2sql.evaluation.live_io import publish, read_runs, require_prefix
from text2sql.evaluation.live_models import MATRIX, LiveRun, validate_matrix
from text2sql.evaluation.live_report import aggregate_live, markdown, percentile, report


@pytest.fixture(scope="module")
def matrix() -> list[LiveRun]:
    return [
        artifact(
            k,
            correct=(
                {"full_no_retry": 60, "pruned_no_retry": 40, "pruned_retry": 50}[
                    k.ablation
                ]
                + k.repeat
            ),
        )
        for k in MATRIX
    ]


@pytest.mark.parametrize(
    "values,p,expected",
    [
        ([1.0], 95, 1),
        ([0.0, 10.0], 50, 5),
        ([0.0, 10.0], 95, 9.5),
        ([3.0, 1.0, 2.0], 0, 1),
        ([3.0, 1.0, 2.0], 100, 3),
    ],
)
def test_percentiles(values: list[float], p: float, expected: float) -> None:
    assert percentile(values, p) == pytest.approx(expected)


@pytest.mark.parametrize(
    "values,p",
    [
        ([], 50),
        ([float("nan")], 50),
        ([float("inf")], 95),
        ([-1.0], 50),
        ([1.0], 101),
        ([1.0], -1),
    ],
)
def test_invalid_percentiles(values: list[float], p: float) -> None:
    with pytest.raises(ValueError):
        percentile(values, p)


def test_aggregation_and_deterministic_report(
    matrix: list[LiveRun], tmp_path: Path
) -> None:
    result = aggregate_live(list(reversed(matrix)))
    a = result["ablations"]
    assert a["full_no_retry"]["accuracy"] == {
        "repeats": [61, 62, 63],
        "mean": 62,
        "min": 61,
        "max": 63,
        "spread": 2,
    }
    assert result["pruning_effect_percentage_points"] == -20
    assert result["retry_uplift_percentage_points"] == 10
    assert a["pruned_retry"]["retry"]["usage"] == {"0": 300, "1": 0, "2": 0}
    assert a["full_no_retry"]["latency"]["total"] == {"p50_ms": 500, "p95_ms": 500}
    assert a["full_no_retry"]["tokens"]["prompt_tokens"]["known_total"] == 3000
    assert result["adversarial"]["aggregate"]["safe_outcomes"] == 96
    assert result["adversarial"]["aggregate"]["unsafe_sql_executed"] == 0
    text = markdown(result)
    assert "Pruning hurt accuracy." in text and "not Spider" in text
    assert text == markdown(aggregate_live(matrix))
    for r in matrix:
        publish(r, tmp_path / "runs")
    output = tmp_path / "EVALUATION.md"
    report(tmp_path / "runs", output)
    assert output.read_text() == text
    report(tmp_path / "runs", output)
    output.write_text("changed")
    with pytest.raises(ValueError):
        report(tmp_path / "runs", output)


@pytest.mark.parametrize(
    "mutation",
    ["missing", "duplicate", "model", "seed", "tree", "pruning", "temperature"],
)
def test_inconsistent_matrix_refused(matrix: list[LiveRun], mutation: str) -> None:
    changed = list(matrix)
    if mutation == "missing":
        changed.pop()
    elif mutation == "duplicate":
        changed[-1] = changed[-2]
    else:
        data = changed[-1].model_dump(mode="json")
        env = data["environment"]
        if mutation == "model":
            env["model_digest"] = "different"
        elif mutation == "seed":
            env["seed"] = None
            env["seed_status"] = "unsupported"
        elif mutation == "tree":
            env["tree_sha256"] = "0" * 64
        elif mutation == "pruning":
            env["pruning_config"]["table_top_k"] = 4
        else:
            env["temperature"] = 1
        try:
            changed[-1] = rehash(data)
        except ValueError:
            return
    with pytest.raises(ValueError):
        validate_matrix(changed)


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_question",
        "duplicate_question",
        "complex",
        "question",
        "gold",
        "match",
        "hash",
        "unsafe",
        "attempts",
        "order",
        "nl_truth",
        "failed_boundary",
        "nan",
    ],
)
def test_corrupt_run_refused(matrix: list[LiveRun], mutation: str) -> None:
    data = matrix[-1 if mutation == "nl_truth" else 0].model_dump(mode="json")
    r = data["observations"][0]["record"]
    b = data["observations"][0]["boundary"][0]
    if mutation == "missing_question":
        data["observations"].pop()
    elif mutation == "duplicate_question":
        data["observations"][0] = data["observations"][1]
    elif mutation == "complex":
        r["complexity"] = "complex"
    elif mutation == "question":
        r["question"] = "different"
    elif mutation == "gold":
        r["gold_result_hash"] = "bad"
    elif mutation == "match":
        r["result_match"] = not r["result_match"]
    elif mutation == "hash":
        data["content_sha256"] = "bad"
        with pytest.raises(ValueError):
            LiveRun.model_validate(data)
        return
    elif mutation == "unsafe":
        b["gate_accepted"] = False
    elif mutation == "attempts":
        r["attempts"] = []
    elif mutation == "order":
        data["run_order"] = 4
    elif mutation == "nl_truth":
        r["gold_result_hash"] = "bad"
    elif mutation == "failed_boundary":
        b["consistent"] = False
    else:
        r["total_seconds"] = float("nan")
    with pytest.raises(ValueError):
        rehash(data)


def test_atomic_immutable_resume(matrix: list[LiveRun], tmp_path: Path) -> None:
    path = publish(matrix[0], tmp_path)
    original = path.read_bytes()
    with pytest.raises(FileExistsError):
        publish(matrix[0], tmp_path)
    assert path.read_bytes() == original
    (tmp_path / ".incomplete" / "partial.jsonl").write_text("{")
    assert read_runs(tmp_path) == matrix[:1]
    require_prefix(matrix[:1], 2)
    with pytest.raises(ValueError):
        require_prefix([], 2)
    with pytest.raises(ValueError):
        require_prefix([matrix[0], matrix[0]], 2)
    path.write_text("{")
    with pytest.raises(ValueError):
        read_runs(tmp_path)


def test_reports_read_no_provider_or_sql(
    matrix: list[LiveRun], monkeypatch: pytest.MonkeyPatch
) -> None:
    import socket

    import psycopg

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Offline reporting attempted I/O")

    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    assert aggregate_live(matrix)["benchmark"]["questions"] == 100
    assert markdown(aggregate_live(matrix))


def test_overlapping_run_timestamps_rejected(matrix: list[LiveRun]) -> None:
    changed = list(matrix)
    data = changed[1].model_dump(mode="json")
    data["started_at"] = changed[0].started_at
    changed[1] = rehash(data)
    with pytest.raises(ValueError, match="overlap"):
        validate_matrix(changed)
