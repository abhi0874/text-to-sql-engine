import pytest
from sqlglot import exp, parse_one

from tests.gate.corpus import VALID_SQL
from text2sql.catalog.models import Snapshot
from text2sql.gate import validate
from text2sql.gate.policy import GatePolicy


@pytest.mark.parametrize("sql", VALID_SQL)
def test_supported_valid(
    sql: str, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    result = validate(sql, gate_snapshot, gate_policy)
    assert result.accepted, result.model_dump()
    assert result.safe_sql and result.effective_limit is not None
    assert 0 <= result.effective_limit <= 100
    tree = parse_one(result.safe_sql, read="postgres")
    assert isinstance(tree.args["limit"], exp.Limit)
    assert (
        validate(result.safe_sql, gate_snapshot, gate_policy).safe_sql
        == result.safe_sql
    )
