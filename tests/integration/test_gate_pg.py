from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from tests.gate.corpus import VALID_SQL
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Snapshot
from text2sql.gate import validate
from text2sql.gate.policy import GatePolicy
from text2sql.seed.load import SetupSettings, reset

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def real_gate_db() -> Iterator[tuple[Snapshot, psycopg.Connection[Any]]]:
    settings = SetupSettings()
    reset(settings)
    with psycopg.connect(settings.database_url.get_secret_value()) as app:
        snapshot = introspect(app)
    assert len(snapshot.tables) == 67
    assert sum(len(t.columns) for t in snapshot.tables) == 255
    with psycopg.connect(settings.query_database_url.get_secret_value()) as conn:
        yield snapshot, conn


@pytest.mark.parametrize("sql", VALID_SQL)
def test_valid_corpus_in_postgres(
    sql: str,
    real_gate_db: tuple[Snapshot, psycopg.Connection[Any]],
    gate_policy: GatePolicy,
) -> None:
    snapshot, conn = real_gate_db
    result = validate(sql, snapshot, gate_policy)
    assert result.accepted, result.model_dump()
    assert result.safe_sql is not None and result.effective_limit is not None
    # Only this fixed, reviewed supported-valid corpus is ever executed. Neither
    # rejected test inputs nor external/generated SQL are passed to this connection.
    with conn.transaction():
        conn.execute("SET LOCAL search_path=pg_catalog,business")
        original_rows = conn.execute(sql).fetchall()
        safe_rows = conn.execute(result.safe_sql).fetchall()
        assert len(safe_rows) <= result.effective_limit
        assert len(safe_rows) == min(len(original_rows), result.effective_limit)
        # ORDER BY cases have deterministic order; unordered LIMIT may choose a
        # different valid subset, so row equality is not asserted indiscriminately.
