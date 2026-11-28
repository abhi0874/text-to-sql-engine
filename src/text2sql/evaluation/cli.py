"""Step 9 commands deliberately expose no live-model evaluation mode."""

import argparse
import json
from pathlib import Path

from text2sql.catalog.embeddings import FakeEmbedder
from text2sql.evaluation.assets import ROOT, load
from text2sql.evaluation.checks import require
from text2sql.evaluation.harness import Ablation, Harness, metadata, save
from text2sql.evaluation.security import evaluate, natural_language
from text2sql.evaluation.verify import baseline, verify
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.llm.fake import FakeClient
from text2sql.pruning.models import PruningSettings


def smoke(directory: Path = ROOT / "results/harness-validation") -> list[Path]:
    benchmark = load()
    snapshot = baseline(benchmark)
    pruning = PruningSettings(embedding_provider="fake", embedding_dimension=16)
    execution = ExecutionSettings()
    paths = []
    with SafeQueryExecutor(snapshot, Path("policies/gate.yaml"), execution) as executor:
        harness = Harness(
            benchmark,
            snapshot,
            executor,
            pruning,
            FakeEmbedder(),
            provider="fake",
            model="scripted-fixture",
        )
        # Same scripted first failure and correction in all ablations. A/B stop;
        # C corrects through the full executor. Gold is used only as a test fixture.
        items = (benchmark.items[0], benchmark.items[6])
        for ablation in Ablation:
            records = [
                harness.run(
                    item,
                    ablation,
                    FakeClient(
                        ["SELECT missing_column FROM business.customers", item.gold_sql]
                    ),
                )
                for item in items
            ]
            expected_attempts = 2 if ablation == Ablation.RETRY else 1
            require(
                all(r.generation_attempt_count == expected_attempts for r in records)
            )
            require(
                all(r.result_match == (ablation == Ablation.RETRY) for r in records)
            )
            meta = metadata(
                benchmark, ablation, 0, "fake", "scripted-fixture", pruning, execution
            )
            paths.append(save(records, meta, directory))
            print(f"HARNESS VALIDATION ONLY: {ablation.value} PASS; {paths[-1]}")
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["validate", "review", "security", "smoke"])
    args = parser.parse_args()
    if args.command == "validate":
        print(json.dumps(verify(), indent=2))
        print(json.dumps(natural_language(), indent=2))
    elif args.command == "review":
        benchmark = load()
        expected = json.loads((ROOT / "questions/expected-v1.json").read_text())
        for item in benchmark.items:
            print(
                json.dumps(
                    {
                        **item.model_dump(mode="json"),
                        "expected": expected["results"][item.id],
                    }
                )
            )
    elif args.command == "security":
        path = ROOT / "results/ast-gate-v1.json"
        print(
            json.dumps(
                {**evaluate(baseline(load()), path), "result_path": str(path)}, indent=2
            )
        )
    else:
        smoke()
