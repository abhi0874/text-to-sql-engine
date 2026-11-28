import logging
from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg_pool import PoolTimeout
from pydantic import SecretStr, ValidationError

from text2sql.catalog.models import Snapshot
from text2sql.execution import SafeQueryExecutor
from text2sql.execution import executor as module
from text2sql.execution.explain import check_cost, total_cost
from text2sql.execution.models import ErrorCode, ExecutionFailure
from text2sql.execution.pool import QueryPool, _identity, _SafePoolLog
from text2sql.execution.settings import ExecutionSettings
from text2sql.execution.values import json_value
from text2sql.gate import validate
from text2sql.gate.models import ValidationResult
from text2sql.gate.policy import GatePolicy

DSN = "postgresql://text2sql_query:fake_password@localhost/text2sql_local"


def settings(**kwargs: Any) -> ExecutionSettings:
    return ExecutionSettings(
        _env_file=None, query_database_url=SecretStr(DSN), **kwargs
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"execution_pool_min_size": 3, "execution_pool_max_size": 2},
        {"execution_pool_min_size": 0},
        {"execution_pool_max_size": 5},
        {"execution_acquire_timeout": 0},
        {"execution_acquire_timeout": float("inf")},
        {"execution_statement_timeout_ms": 0},
        {"execution_statement_timeout_ms": 30001},
        {"execution_max_cost": 0},
        {"execution_max_cost": float("nan")},
        {"execution_row_cap": 0},
        {"execution_row_cap": 101},
    ],
)
def test_settings_bounds(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        settings(**changes)


@pytest.mark.parametrize(
    "dsn",
    [
        DSN.replace("text2sql_query:", "text2sql_app:"),
        DSN.replace("text2sql_query:", "text2sql_local:"),
        "bad DSN",
        DSN + "?options=-cstatement_timeout=0",
        DSN.replace(":fake_password", ""),
    ],
)
def test_credentials_rejected(dsn: str) -> None:
    with pytest.raises(ValidationError) as exc:
        ExecutionSettings(_env_file=None, query_database_url=SecretStr(dsn))
    assert "fake_password" not in str(exc.value)


@pytest.mark.parametrize(
    "value",
    [
        None,
        {},
        [],
        [{}, {}],
        [{}],
        [{"Plan": None}],
        [{"Plan": {"Total Cost": 1}}],
        [{"Plan": {"Node Type": "Limit"}}],
        *[
            [{"Plan": {"Node Type": "Limit", "Total Cost": v}}]
            for v in [None, "1", True, -1, float("nan"), float("inf"), 10**400]
        ],
        [{"Plan": {"Node Type": "Limit", "Total Cost": 1}, "Execution Time": 2}],
    ],
)
def test_invalid_plan(value: object) -> None:
    with pytest.raises(ExecutionFailure) as exc:
        total_cost(value)
    assert exc.value.error.code == ErrorCode.EXPLAIN


def test_plan_threshold() -> None:
    cost = total_cost([{"Plan": {"Node Type": "Limit", "Total Cost": 2.67}}])
    assert cost == 2.67
    check_cost(cost, cost)
    with pytest.raises(ExecutionFailure) as exc:
        check_cost(cost, 0.01)
    assert exc.value.error.code == ErrorCode.COST


class Harness:
    def __init__(self, failure: str = "", cost: float = 2.67) -> None:
        self.events: list[str] = []
        self.failure = failure
        self.cost = cost
        self._pool = self
        self.description = [type("Column", (), {"name": "id", "type_code": 23})()]
        self.named = False
        self.safe_sql = ""

    def open(self) -> None:
        self.events.append("open")

    def close(self) -> None:
        self.events.append("close")

    @contextmanager
    def connection(self) -> Any:
        self.events.append("acquire")
        if self.failure == "pool":
            raise PoolTimeout("sensitive_password")
        yield self

    @contextmanager
    def transaction(self) -> Any:
        self.events.append("transaction")
        try:
            yield self
        except BaseException:
            self.events.append("rollback")
            raise
        else:
            self.events.append("commit")

    @contextmanager
    def cursor(self, name: str = "") -> Any:
        self.named = bool(name)
        yield self

    def execute(self, query: Any, params: object = None) -> None:
        text = query.as_string() if isinstance(query, psycopg.sql.Composable) else query
        if text.startswith("SET TRANSACTION"):
            assert "READ ONLY" in text
            self.events.append("read_only")
        elif text.startswith("SET LOCAL"):
            self.events.append("search_path")
        elif text.startswith("SELECT set_config"):
            assert params == ("3000",)
            self.events.append("timeout")
        elif text.startswith("EXPLAIN"):
            assert text == "EXPLAIN (FORMAT JSON) " + self.safe_sql
            self.events.append("explain")
            if self.failure == "explain":
                raise psycopg.ProgrammingError("secret_database_path")
        else:
            assert self.named and text == self.safe_sql
            self.events.append("execute")
            if self.failure == "database":
                raise psycopg.DataError("secret_database_path")
            if self.failure == "timeout":
                raise psycopg.errors.QueryCanceled("secret_timeout")
            if self.failure == "internal":
                raise RuntimeError("secret_internal")

    def fetchone(self) -> Any:
        if self.failure == "no_plan":
            return None
        if self.failure == "malformed":
            return ({},)
        return ([{"Plan": {"Node Type": "Limit", "Total Cost": self.cost}}],)

    def fetchmany(self, count: int) -> list[tuple[int]]:
        self.events.append("fetch:" + str(count))
        assert count == 11
        if self.failure == "description":
            self.description = None  # type: ignore[assignment]
        return [(i,) for i in range(count)]


def setup_executor(
    monkeypatch: pytest.MonkeyPatch,
    snapshot: Snapshot,
    policy: GatePolicy,
    harness: Harness,
) -> SafeQueryExecutor:
    monkeypatch.setattr(module, "QueryPool", lambda config: harness)
    actual = validate

    def gate(sql: str, snap: Snapshot, pol: GatePolicy) -> ValidationResult:
        harness.events.append("gate")
        result = actual(sql, snap, pol)
        harness.safe_sql = result.safe_sql or ""
        return result

    monkeypatch.setattr(module, "validate", gate)
    return SafeQueryExecutor(snapshot, policy, settings(execution_row_cap=10))


def test_ordering_and_row_cap(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    h = Harness()
    executor = setup_executor(monkeypatch, gate_snapshot, gate_policy, h)
    actual = check_cost

    def cost_check(cost: float, maximum: float) -> None:
        h.events.append("cost_check")
        actual(cost, maximum)

    monkeypatch.setattr(module, "check_cost", cost_check)
    with executor:
        result = executor.execute("SELECT id FROM business.customers")
    assert result.success and result.returned_row_count == 10 and result.truncated
    assert h.events == [
        "open",
        "gate",
        "acquire",
        "transaction",
        "read_only",
        "search_path",
        "timeout",
        "explain",
        "cost_check",
        "execute",
        "fetch:11",
        "commit",
        "close",
    ]
    assert (
        result.effective_limit == 100
        and result.safe_sql
        and result.safe_sql.endswith("LIMIT 100")
    )
    assert "fake_password" not in result.model_dump_json()


def test_gate_rejection_no_database(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    h = Harness()
    executor = setup_executor(monkeypatch, gate_snapshot, gate_policy, h)
    result = executor.execute("DELETE FROM business.orders")
    assert result.error and result.error.code == ErrorCode.GATE
    assert result.gate_violations[0].category.value == "security"
    assert h.events == ["gate"]
    print("DELETE: gate_rejected; EXPLAIN calls=0; execution calls=0")


@pytest.mark.parametrize(
    "change",
    [
        {"safe_sql": None},
        {"safe_sql": " "},
        {"effective_limit": None},
        {"effective_limit": 101},
        {"effective_limit": -1},
        {"effective_limit": True},
        {
            "violations": validate(
                "DELETE FROM x",
                Snapshot(database="x", tables=()),
                __import__("pathlib").Path("policies/gate.yaml"),
            ).violations
        },
    ],
)
def test_invalid_gate(
    monkeypatch: pytest.MonkeyPatch,
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    change: dict[str, object],
) -> None:
    h = Harness()
    executor = setup_executor(monkeypatch, gate_snapshot, gate_policy, h)
    result = validate("SELECT 1", gate_snapshot, gate_policy).model_copy(update=change)
    monkeypatch.setattr(module, "validate", lambda *args: result)
    out = executor.execute("SELECT 1")
    assert out.error and out.error.code == ErrorCode.INVALID_GATE
    assert not h.events


@pytest.mark.parametrize(
    "failure,code",
    [
        ("pool", ErrorCode.POOL),
        ("explain", ErrorCode.EXPLAIN),
        ("no_plan", ErrorCode.EXPLAIN),
        ("malformed", ErrorCode.EXPLAIN),
        ("database", ErrorCode.DATABASE),
        ("timeout", ErrorCode.TIMEOUT),
        ("internal", ErrorCode.INTERNAL),
        ("description", ErrorCode.DATABASE),
    ],
)
def test_failures(
    monkeypatch: pytest.MonkeyPatch,
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    failure: str,
    code: ErrorCode,
    caplog: pytest.LogCaptureFixture,
) -> None:
    h = Harness(failure)
    executor = setup_executor(monkeypatch, gate_snapshot, gate_policy, h)
    result = executor.execute("SELECT id FROM business.customers")
    assert (
        not result.success
        and not result.rows
        and result.error
        and result.error.code == code
    )
    assert "secret" not in result.model_dump_json() + caplog.text
    assert "sensitive_password" not in result.model_dump_json() + caplog.text
    if failure != "pool":
        assert "rollback" in h.events
    if code == ErrorCode.EXPLAIN:
        assert "execute" not in h.events


def test_cost_prevents_execute(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    h = Harness(cost=501)
    executor = setup_executor(monkeypatch, gate_snapshot, gate_policy, h)
    r = executor.execute("SELECT id FROM business.customers")
    assert r.error and r.error.code == ErrorCode.COST and r.estimated_cost == 501
    assert (
        r.cost_threshold == 500 and "execute" not in h.events and "rollback" in h.events
    )


def test_pool_lifecycle_sanitized(monkeypatch: pytest.MonkeyPatch) -> None:
    pool = QueryPool(settings())

    def fail(**kwargs: object) -> None:
        raise RuntimeError("secret_connect")

    monkeypatch.setattr(pool._pool, "open", fail)
    with pytest.raises(ExecutionFailure) as exc:
        pool.open()
    assert exc.value.error.code == ErrorCode.POOL and pool._pool.closed
    assert "secret" not in str(exc.value)
    record = logging.LogRecord(
        "psycopg.pool", 30, "", 0, "secret %s", ("password",), None
    )
    assert _SafePoolLog().filter(record)
    assert record.getMessage() == "Execution pool lifecycle event"
    h = Harness()
    monkeypatch.setattr(h, "execute", lambda *args: None)
    with pytest.raises(ExecutionFailure):
        _identity(h)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "value,expected",
    [
        (Decimal("1.20"), "1.20"),
        (date(2024, 1, 1), "2024-01-01"),
        (datetime(2024, 1, 1), "2024-01-01T00:00:00"),
        (time(1, 2, 3), "01:02:03"),
        (UUID(int=0), "00000000-0000-0000-0000-000000000000"),
        (b"\xff", "/w=="),
        ([1, None, True], [1, None, True]),
        ({"a": (1, 2)}, {"a": [1, 2]}),
        (1.2, 1.2),
    ],
)
def test_values(value: object, expected: object) -> None:
    assert json_value(value) == expected


@pytest.mark.parametrize("value", [object(), float("inf"), Decimal("NaN"), {1: "x"}])
def test_invalid_values(value: object) -> None:
    with pytest.raises(ValueError):
        json_value(value)
