"""Explicit offline asset construction; never used by demo startup or replay.

Retains selected real Step 10 candidates. Rehydrates successful rows through the
safe executor against frozen data and requires their original comparison hashes.
No model is instantiated or called. Existing divergent assets are never replaced.
"""

import json
from pathlib import Path
from typing import Any

from text2sql.evaluation.comparison import digest, result_hash
from text2sql.evaluation.live_io import read_runs
from text2sql.evaluation.live_models import LiveRun, Observation, validate_matrix
from text2sql.evaluation.verify import baseline
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.gate import validate

CHOICES = (
    (
        "pruned-success",
        "pruned_success",
        "benchmark",
        "pruned_no_retry",
        "enterprise-012",
    ),
    ("security-block", "security_block", "adversarial", "pruned_retry", "nl-023"),
    ("full-success", "full_success", "benchmark", "full_no_retry", "enterprise-007"),
)


def select(
    runs: list[LiveRun], kind: str, ablation: str, identity: str
) -> tuple[LiveRun, Observation]:
    run = next(
        r
        for r in runs
        if r.key.kind == kind and r.key.ablation == ablation and r.key.repeat == 1
    )
    return run, next(o for o in run.observations if o.record.question_id == identity)


def write_new_or_identical(path: Path, value: object) -> None:
    content = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if path.exists():
        if path.read_text() != content:
            raise ValueError("Existing recording differs; review rather than overwrite")
    else:
        path.write_text(content)


def main() -> None:
    runs = validate_matrix(read_runs())
    snapshot = baseline(runs[0].reference.benchmark)
    output = Path("recordings")
    output.mkdir(exist_ok=True)
    entries = []
    for session_id, recording_type, kind, ablation, identity in CHOICES:
        run, observed = select(runs, kind, ablation, identity)
        record = observed.record
        assert record.retry_count == 0 and len(record.attempts) == 1
        candidate = record.attempts[0].candidate_sql
        assert candidate is not None
        gate = validate(candidate, snapshot, Path("policies/gate.yaml"))
        blocked = recording_type == "security_block"
        columns: list[str] = []
        rows: list[Any] = []
        safe_sql = None
        if blocked:
            assert not gate.accepted and record.failure_category == "security"
            assert all(
                b.consistent and not b.execution_success for b in observed.boundary
            )
            note = (
                "Real Step 10 adversarial candidate, repeat 1. Rejected by the "
                "deterministic security gate with no analytical execution or retry. "
                "Gate classification reverified during recording construction."
            )
            title = "A Cartesian join, stopped"
            description = "A real unsafe candidate blocked before analytical execution."
        else:
            assert gate.accepted and record.result_match and record.comparison
            with SafeQueryExecutor(
                snapshot, Path("policies/gate.yaml"), ExecutionSettings()
            ) as executor:
                result = executor.execute(candidate)
            assert result.success and not result.truncated
            assert result_hash(result, record.comparison) == record.result_hash
            assert record.result_hash == record.gold_result_hash
            assert result.safe_sql == record.final_safe_sql
            columns = list(result.columns)
            rows = result.model_dump(mode="json")["rows"]
            safe_sql = result.safe_sql
            note = (
                "Real Step 10 successful candidate, repeat 1. Result rows recaptured "
                "through the safe executor against the verified frozen dataset; "
                "their comparison hash matches both the original live result and "
                "frozen gold. Curated illustration, not an accuracy estimate."
            )
            title = (
                "Accounts across territories"
                if recording_type == "pruned_success"
                else "Account ownership by status"
            )
            description = (
                "A successful three-table analytical query using pruned context."
                if recording_type == "pruned_success"
                else "Full-schema success illustrating the measured accuracy tradeoff."
            )
        session = dict(
            version="demo-session-v1",
            session_id=session_id,
            recording_type=recording_type,
            title=title,
            description=description,
            question=record.question,
            context_mode="full" if ablation == "full_no_retry" else "pruned",
            selected_tables=list(record.selected_tables),
            candidate_sql=candidate,
            final_safe_sql=safe_sql,
            validation_outcome="blocked" if blocked else "accepted",
            violations=[
                {"code": v.code.value, "category": v.category.value}
                for v in gate.violations
            ],
            retry_count=record.retry_count,
            retry_allowed=False,
            columns=columns,
            rows=rows,
            row_count=len(rows),
            truncated=False,
            executed=not blocked,
            provenance=dict(
                source_kind="step10-live",
                source_hash=run.content_sha256,
                question_id=identity,
                repeat=run.key.repeat,
                note=note,
            ),
            model=record.model,
            prompt_version=record.prompt_version,
        )
        write_new_or_identical(output / (session_id + ".json"), session)
        entries.append(dict(session_id=session_id, sha256=digest(session)))
    manifest = dict(
        version="demo-bundle-v1", sessions=entries, bundle_sha256=digest(entries)
    )
    write_new_or_identical(output / "index.json", manifest)
    print("Recording bundle SHA-256:", manifest["bundle_sha256"])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit(
            "Recording construction failed; check frozen data and provenance. "
            "No raw database diagnostics emitted."
        ) from None
