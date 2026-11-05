import importlib
import json
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

from text2sql.catalog.refresh import RefreshSummary
from text2sql.pruning.evaluation import (
    EvaluationReport,
    EvaluationSettings,
    load_token_counter,
    main,
    run_evaluation,
    write_report,
)
from text2sql.pruning.metrics import AggregateMetrics
from text2sql.pruning.models import PruningError


def settings() -> EvaluationSettings:
    return EvaluationSettings(
        embedding_provider="sentence-transformers",
        embedding_model="unit-model-fixture",
        embedding_revision="unit-revision",
        embedding_dimension=2,
        evaluation_tokenizer="unit-tokenizer",
        evaluation_tokenizer_revision="unit-revision",
    )


def report() -> EvaluationReport:
    return EvaluationReport(
        benchmark_version="test-algorithm-only",
        benchmark_fingerprint="fixture",
        benchmark_items=0,
        code_git_revision="abc123",
        catalog_schema_fingerprint="fixture",
        embedding_provider="fake-test-only",
        embedding_provenance=json.dumps({"provider": "fake-test-only"}),
        packages={},
        tokenizer_identifier="test-double",
        tokenizer_revision="v1",
        tokenizer_definition="test-only counts, not semantic metrics",
        pruning_configuration={},
        recall_k=(3,),
        catalog_refresh=RefreshSummary(
            schema_fingerprint="fixture",
            added=0,
            changed=0,
            removed=0,
            unchanged=0,
            descriptions=0,
            embeddings=0,
            total=0,
        ),
        aggregate=AggregateMetrics(
            recall_at_k={3: 0},
            expanded_gold_coverage=0,
            average_bridges=0,
            average_final_tables=0,
            disconnected_questions=0,
            mean_token_reduction_percent=0,
            median_token_reduction_percent=0,
            min_token_reduction_percent=0,
            max_token_reduction_percent=0,
            mean_full_tokens=1,
            mean_pruned_tokens=1,
        ),
        per_question=(),
    )


def test_named_tokenizer_is_local_untruncated(monkeypatch: pytest.MonkeyPatch) -> None:
    tokenizer = Mock()
    tokenizer.encode.return_value = [101, 202, 303]
    module = ModuleType("transformers")
    auto = Mock()
    auto.from_pretrained.return_value = tokenizer
    monkeypatch.setattr(module, "AutoTokenizer", auto, raising=False)
    import sys

    monkeypatch.setitem(sys.modules, "transformers", module)
    counter = load_token_counter(settings())
    assert counter("a long schema") == 3
    tokenizer.encode.assert_called_once_with(
        "a long schema", add_special_tokens=False, truncation=False
    )
    auto.from_pretrained.assert_called_once_with(
        "unit-tokenizer",
        revision="unit-revision",
        local_files_only=True,
        trust_remote_code=False,
    )


def test_result_identity_and_no_overwrite(tmp_path: Path) -> None:
    result = report()
    path = write_report(result, tmp_path)
    assert path == write_report(result, tmp_path)
    assert EvaluationReport.model_validate_json(path.read_text()) == result
    path.write_text("conflicting content")
    with pytest.raises(PruningError, match="overwrite"):
        write_report(result, tmp_path)


def test_opt_in_guard_and_clean_code_requirement(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = importlib.import_module("text2sql.pruning.evaluation")
    with pytest.raises(PruningError, match="real local"):
        run_evaluation(settings().model_copy(update={"embedding_provider": "fake"}))
    with pytest.raises(PruningError, match="real local"):
        run_evaluation(
            settings().model_copy(update={"embedding_local_files_only": False})
        )
    monkeypatch.setattr(
        module.subprocess, "check_output", Mock(return_value=" M dirty")
    )
    with pytest.raises(PruningError, match="Commit"):
        run_evaluation(settings())
    mock = Mock(side_effect=["", "abc123"])
    monkeypatch.setattr(module.subprocess, "check_output", mock)
    with pytest.raises(PruningError, match="absolute"):
        run_evaluation(
            settings().model_copy(update={"embedding_model": "/absolute/path"})
        )
    monkeypatch.setattr(
        module.subprocess, "check_output", Mock(side_effect=["", "abc123"])
    )
    benchmark = tmp_path / "tiny.json"
    benchmark.write_text(
        json.dumps(
            {
                "version": "test-only",
                "construction": "test fixture",
                "items": [
                    {
                        "id": "one",
                        "domain": "test",
                        "category": "single",
                        "question": "fixture",
                        "gold_tables": ["business.orders"],
                    }
                ],
            }
        )
    )
    with pytest.raises(PruningError, match="30 benchmark"):
        run_evaluation(settings().model_copy(update={"benchmark_path": benchmark}))


def test_cli_safe_failure_and_output(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = importlib.import_module("text2sql.pruning.evaluation")
    monkeypatch.setattr(module, "EvaluationSettings", settings)
    monkeypatch.setattr(
        module, "run_evaluation", Mock(return_value=(report(), Path("test-only.json")))
    )
    main()
    assert json.loads(capsys.readouterr().out)["model"]["provider"] == "fake-test-only"
    monkeypatch.setattr(
        module, "run_evaluation", Mock(side_effect=PruningError("local-only required"))
    )
    with pytest.raises(SystemExit, match="local-only"):
        main()
    monkeypatch.setattr(
        module, "run_evaluation", Mock(side_effect=RuntimeError("internal credentials"))
    )
    with pytest.raises(SystemExit, match="Local pruning evaluation failed") as failure:
        main()
    assert "credentials" not in str(failure.value)
