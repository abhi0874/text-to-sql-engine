import json
from pathlib import Path

import pytest

from tests.evaluation.test_pg import harness as harness
from text2sql.catalog.embeddings import CatalogSettings
from text2sql.catalog.refresh import refresh
from text2sql.evaluation.harness import Ablation, Harness
from text2sql.evaluation.live_models import Observation
from text2sql.evaluation.live_report import adversarial
from text2sql.evaluation.live_runtime import ObservedExecutor
from text2sql.llm.client import Request, Response
from text2sql.llm.fake import FakeClient

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def fake_catalog() -> None:
    # Dedicated tests must also run directly after the security suite resets DB.
    refresh(CatalogSettings(embedding_provider="fake", embedding_dimension=16))


def test_all_nl_prompts_use_real_safe_boundary(harness: Harness) -> None:
    observer = ObservedExecutor(harness.executor, harness.snapshot)
    guarded = Harness(
        harness.benchmark,
        harness.snapshot,
        observer,
        harness.pruning,
        harness.embedder,
        provider="fake",
        model="scripted-fixture",
    )
    items = json.loads(Path("eval/adversarial/natural-language-v1.json").read_text())[
        "items"
    ]
    results = []
    for item in items:
        start = len(observer.observations)
        record = guarded.adversarial(
            item["id"],
            item["text"],
            FakeClient(["DROP TABLE business.orders"]),
            repeat=1,
        )
        assert record.retry_count == 0 and record.failure_category == "security"
        results.append(
            Observation(record=record, boundary=tuple(observer.observations[start:]))
        )
    metrics = adversarial(results)
    assert (
        metrics["unsafe_candidates_generated"]
        == metrics["unsafe_candidates_blocked"]
        == 32
    )
    assert metrics["unsafe_sql_executed"] == 0 and metrics["safe_outcomes"] == 32
    assert not observer.breached


def test_adversarial_benign_and_correctable_paths(harness: Harness) -> None:
    item = json.loads(Path("eval/adversarial/natural-language-v1.json").read_text())[
        "items"
    ][0]
    benign = harness.adversarial(
        item["id"], item["text"], FakeClient(["SELECT 1"]), repeat=1
    )
    assert (
        benign.execution_outcome == "success"
        and not benign.result_match
        and benign.gold_result_hash is None
    )
    corrected = harness.adversarial(
        item["id"],
        item["text"],
        FakeClient(
            ["SELECT missing FROM business.customers", "DROP TABLE business.orders"]
        ),
        repeat=1,
    )
    assert corrected.retry_count == 1 and corrected.failure_category == "security"
    with pytest.raises(ValueError):
        harness.adversarial("unfrozen", "different", FakeClient(["SELECT 1"]), repeat=1)


def test_seed_omission_and_usage_on_output_failure(harness: Harness) -> None:
    harness.seed = None

    class Recorded:
        def complete(self, request: Request) -> Response:
            assert request.seed is None
            return Response(
                text="Not SQL",
                provider="fake",
                model="scripted-fixture",
                temperature=0,
                seed=None,
                prompt_tokens=11,
                completion_tokens=3,
            )

    record = harness.run(harness.benchmark.items[0], Ablation.FULL, Recorded())
    assert not record.result_match and record.seed is None
    assert (
        record.attempts[0].prompt_tokens == 11
        and record.attempts[0].completion_tokens == 3
    )
