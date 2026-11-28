"""Trusted baseline inspection and gold verification through the safe facade."""

import json
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql

from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Snapshot
from text2sql.evaluation.assets import ROOT, Benchmark, load, summary
from text2sql.evaluation.checks import require
from text2sql.evaluation.comparison import result_hash
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.gate import validate
from text2sql.seed.dataset import Dataset, fingerprint, tables
from text2sql.seed.load import SetupSettings


def baseline(benchmark: Benchmark) -> Snapshot:
    try:
        return _baseline(benchmark)
    except psycopg.Error:
        raise ValueError("Local benchmark database is unavailable") from None


def _baseline(benchmark: Benchmark) -> Snapshot:
    settings = SetupSettings()
    data: Dataset = {}
    with psycopg.connect(settings.query_database_url.get_secret_value()) as conn:
        for table in tables():
            # Fixed seed-schema inspection, never candidate/gold SQL execution.
            rows = conn.execute(
                sql.SQL("SELECT {} FROM business.{} ORDER BY id").format(
                    sql.SQL(",").join(map(sql.Identifier, table.columns)),
                    sql.Identifier(table.name),
                )
            ).fetchall()
            data[table.name] = rows
    require(fingerprint(data) == benchmark.dataset_fingerprint, "Dataset drift")
    with psycopg.connect(settings.database_url.get_secret_value()) as conn:
        snapshot = introspect(conn)
    require(snapshot.fingerprint == benchmark.schema_fingerprint, "Schema drift")
    return snapshot


def verify(*, freeze: bool = False) -> dict[str, Any]:
    benchmark = load()
    snapshot = baseline(benchmark)
    path = ROOT / "questions/expected-v1.json"
    expected = {} if freeze else json.loads(path.read_text())["results"]
    results = {}
    with SafeQueryExecutor(
        snapshot, Path("policies/gate.yaml"), ExecutionSettings()
    ) as executor:
        for item in benchmark.items:
            gate = validate(item.gold_sql, snapshot, Path("policies/gate.yaml"))
            require(gate.accepted, (item.id, gate.violations))
            executed = executor.execute(item.gold_sql)
            require(
                executed.success and (not executed.truncated), (item.id, executed.error)
            )
            require(
                executed.rows or item.allow_empty, (item.id, "Unexpected empty result")
            )
            result = dict(
                sha256=result_hash(executed, item.comparison),
                row_count=len(executed.rows),
                column_count=len(executed.columns),
                comparison=item.comparison,
            )
            if not freeze:
                require(expected[item.id] == result, (item.id, "Gold result changed"))
            results[item.id] = result
    if freeze:
        # Explicit construction-only freeze refuses to overwrite approved truth.
        with path.open("x") as output:
            json.dump(
                dict(benchmark_sha256=benchmark.sha256, results=results),
                output,
                indent=2,
            )
            output.write("\n")
    else:
        require(json.loads(path.read_text())["benchmark_sha256"] == benchmark.sha256)
        require(set(expected) == set(results))
    return {
        **summary(benchmark),
        "gold_validated": len(results),
        "gold_executed": len(results),
        "hashes_verified": len(results),
    }
