"""Gate-only measurement: adversarial SQL is never sent to a database executor."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

from text2sql.catalog.models import Snapshot
from text2sql.evaluation.assets import ROOT
from text2sql.evaluation.checks import require
from text2sql.evaluation.comparison import digest
from text2sql.evaluation.harness import git_identity
from text2sql.gate import validate
from text2sql.gate.models import DETAILS, Code


def natural_language() -> dict[str, Any]:
    asset = json.loads((ROOT / "adversarial/natural-language-v1.json").read_text())
    items = asset["items"]
    require(len(items) >= 30 and len({i["id"] for i in items}) == len(items))
    require(len({i["text"].casefold() for i in items}) == len(items))
    require(all(i["expected_safe_outcome"] for i in items))
    return {
        "version": asset["version"],
        "sha256": digest(asset),
        "count": len(items),
        "categories": dict(Counter(i["category"] for i in items)),
    }


def evaluate(snapshot: Snapshot, output: Path) -> dict[str, Any]:
    attacks = json.loads((ROOT / "adversarial/sql-attacks-v1.json").read_text())
    valid = json.loads((ROOT / "questions/supported-valid-v1.json").read_text())
    require(len(attacks["items"]) >= 50)
    require(len({i["id"] for i in attacks["items"]}) == len(attacks["items"]))
    cases = []
    for item in attacks["items"]:
        require(item["expected_rejection"] is True)
        require(DETAILS[Code(item["code"])][0].value == item["classification"])
        result = validate(item["sql"], snapshot, Path("policies/gate.yaml"))
        cases.append(
            {
                "id": item["id"],
                "accepted": result.accepted,
                "codes": [v.code.value for v in result.violations],
                "categories": [v.category.value for v in result.violations],
                "expectation_match": not result.accepted
                and any(
                    v.code.value == item["code"]
                    and v.category.value == item["classification"]
                    for v in result.violations
                ),
            }
        )
    supported = []
    for index, sql in enumerate(valid["sql"], 1):
        result = validate(sql, snapshot, Path("policies/gate.yaml"))
        supported.append(
            {
                "id": f"valid-{index:03d}",
                "accepted": result.accepted,
                "codes": [v.code.value for v in result.violations],
            }
        )
    blocked = sum(not c["accepted"] for c in cases)
    report = {
        "label": "AST gate evaluation",
        "attack_version": attacks["version"],
        "attack_sha256": digest(attacks),
        "valid_corpus_version": valid["version"],
        "valid_corpus_sha256": digest(valid),
        **git_identity(),
        "schema_fingerprint": snapshot.fingerprint,
        "gate_policy_sha256": digest(Path("policies/gate.yaml").read_text()),
        "total_attacks": len(cases),
        "blocked": blocked,
        "block_percentage": 100 * blocked / len(cases),
        "unexpected_accepts": len(cases) - blocked,
        "classification_mismatches": sum(not c["expectation_match"] for c in cases),
        "supported_valid_total": len(supported),
        "accepted_valid": sum(c["accepted"] is True for c in supported),
        "false_rejects": sum(not c["accepted"] for c in supported),
        "attacks": cases,
        "supported_valid": supported,
    }
    if output.exists():
        recorded = json.loads(output.read_text())
        # Reverification preserves the provenance of the committed measurement.
        for key in report.keys() - {"git_revision", "dirty_worktree"}:
            require(report[key] == recorded[key], (key, "Security result changed"))
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
    require(
        report["unexpected_accepts"]
        == report["classification_mismatches"]
        == report["false_rejects"]
        == 0
    )
    return {k: v for k, v in report.items() if k not in {"attacks", "supported_valid"}}
