import json
from pathlib import Path

import pytest

from text2sql.catalog.models import Snapshot
from text2sql.gate import validate
from text2sql.gate.models import Code, Rejected
from text2sql.gate.policy import GatePolicy, load_policy


def test_committed_policy_and_schema() -> None:
    policy = load_policy(Path("policies/gate.yaml"))
    assert (policy.max_limit, policy.max_joins, policy.max_query_depth) == (100, 8, 8)
    assert policy.allowed_schemas == ("business",)
    assert (
        json.loads(Path("policies/gate.schema.json").read_text())
        == GatePolicy.model_json_schema()
    )


@pytest.mark.parametrize(
    "change",
    [
        "missing_file",
        "malformed",
        "unknown",
        "missing_field",
        "bool",
        "string_int",
        "limit_zero",
        "limit_large",
        "empty_schemas",
        "duplicate_schemas",
        "reserved",
        "pattern_regex",
        "pattern_middle",
        "uppercase",
        "duplicate_pattern",
        "duplicate_key",
        "aliases",
        "not_mapping",
        "nested",
        "big",
        "joins_zero",
        "depth_zero",
    ],
)
def test_invalid_policy_fails_closed(
    change: str,
    tmp_path: Path,
    gate_snapshot: Snapshot,
) -> None:
    raw = Path("policies/gate.yaml").read_text()
    modifications = {
        "malformed": "[invalid",
        "unknown": raw + "unknown: true\n",
        "missing_field": raw.replace("max_limit: 100\n", ""),
        "bool": raw.replace("max_limit: 100", "max_limit: true"),
        "string_int": raw.replace("max_limit: 100", 'max_limit: "100"'),
        "limit_zero": raw.replace("max_limit: 100", "max_limit: 0"),
        "limit_large": raw.replace("max_limit: 100", "max_limit: 101"),
        "empty_schemas": raw.replace("[business]", "[]"),
        "duplicate_schemas": raw.replace("[business]", "[business, business]"),
        "reserved": raw.replace("[business]", "[pg_catalog]"),
        "pattern_regex": raw.replace("pg_sleep*", "pg_(sleep|read).*"),
        "pattern_middle": raw.replace("pg_sleep*", "pg_*sleep"),
        "uppercase": raw.replace("pg_sleep*", "PG_SLEEP*"),
        "duplicate_pattern": raw + "  - set_config\n",
        "duplicate_key": raw + "max_limit: 100\n",
        "aliases": "x: &x [business]\nallowed_schemas: *x\n",
        "not_mapping": "- business\n",
        "nested": raw + "nested: {x: 1}\n",
        "big": "#" * 32769,
        "joins_zero": raw.replace("max_joins: 8", "max_joins: 0"),
        "depth_zero": raw.replace("max_query_depth: 8", "max_query_depth: 0"),
    }
    path = tmp_path / "policy.yaml"
    if change != "missing_file":
        path.write_text(modifications[change])
    with pytest.raises(Rejected) as error:
        load_policy(path)
    assert error.value.violation.code == Code.POLICY
    result = validate("SELECT 1", gate_snapshot, path)
    assert not result.accepted and result.safe_sql is None
    assert result.violations[0].code == Code.POLICY
