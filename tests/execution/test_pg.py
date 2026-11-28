"""Real local PostgreSQL runtime proofs. Raw statements occur only in these tests."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest
from psycopg.pq import TransactionStatus

from tests.gate.corpus import VALID_SQL
from text2sql.catalog.introspection import introspect
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.execution import executor as module
from text2sql.execution.models import ErrorCode
from text2sql.execution.settings import QUERY_ROLE
from text2sql.gate.policy import GatePolicy
from text2sql.seed.load import SetupSettings, reset

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def executor(gate_policy: GatePolicy) -> Iterator[SafeQueryExecutor]:
    setup = SetupSettings()
    reset(setup)
    with psycopg.connect(setup.database_url.get_secret_value()) as conn:
        snapshot = introspect(conn)
    assert len(snapshot.tables) == 67
    config = ExecutionSettings(execution_pool_min_size=1, execution_pool_max_size=1)
    with SafeQueryExecutor(snapshot, gate_policy, config) as instance:
        yield instance
    assert instance._pool._pool.closed


def reuse(executor: SafeQueryExecutor, pid: int) -> None:
    with executor._pool._pool.connection() as conn:
        assert conn.info.backend_pid == pid
        assert conn.info.transaction_status == TransactionStatus.IDLE
        assert conn.execute("SELECT 1").fetchone() == (1,)
        assert conn.execute("SHOW statement_timeout").fetchone() == ("0",)
    assert executor.execute("SELECT id FROM business.customers LIMIT 1").success


@pytest.mark.parametrize("sql", VALID_SQL)
def test_executor_corpus(executor: SafeQueryExecutor, sql: str) -> None:
    r = executor.execute(sql)
    assert r.success, r.model_dump()
    assert r.estimated_cost is not None and r.estimated_cost <= 500
    assert r.returned_row_count == len(r.rows) <= 100
    assert r.safe_sql and r.effective_limit is not None


def test_identity_readonly_timeout(
    executor: SafeQueryExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = executor._pool._pool
    original_connection = pool.connection

    @contextmanager
    def without_role_default(*args: Any, **kwargs: Any) -> Any:
        with original_connection(*args, **kwargs) as conn:
            conn.execute("SET default_transaction_read_only=off")
            yield conn

    monkeypatch.setattr(pool, "connection", without_role_default)
    original_cursor = psycopg.Connection.cursor
    evidence = []

    def probe(conn: Any, *args: Any, **kwargs: Any) -> Any:
        if kwargs.get("name", "").startswith("query_"):
            evidence.append(
                (
                    conn.execute("SELECT current_user").fetchone(),
                    conn.execute("SHOW transaction_read_only").fetchone(),
                    conn.execute("SHOW statement_timeout").fetchone(),
                    conn.execute("SHOW search_path").fetchone(),
                )
            )
        return original_cursor(conn, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "cursor", probe)
    result = executor.execute("SELECT id FROM business.customers")
    assert result.success and evidence == [
        ((QUERY_ROLE,), ("on",), ("3s",), ("pg_catalog",))
    ]
    print("executor transaction:", evidence[0])
    print(
        "allowed:",
        result.safe_sql,
        "cost=",
        result.estimated_cost,
        "threshold=",
        result.cost_threshold,
    )


def test_cost_rejection_and_reuse(
    executor: SafeQueryExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    with executor._pool._pool.connection() as conn:
        pid = conn.info.backend_pid
    calls = []
    original = psycopg.ServerCursor.execute

    def spy(cursor: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return original(cursor, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(psycopg.ServerCursor, "execute", spy)
        m.setattr(
            executor,
            "_settings",
            executor._settings.model_copy(update={"execution_max_cost": 0.01}),
        )
        r = executor.execute("SELECT id FROM business.customers")
        assert r.error and r.error.code == ErrorCode.COST and not calls
        assert r.estimated_cost is not None and r.cost_threshold is not None
        assert r.estimated_cost > r.cost_threshold
        print(
            "cost rejection:",
            r.estimated_cost,
            r.cost_threshold,
            r.error.code.value,
            "execution calls=",
            len(calls),
        )
    reuse(executor, pid)
    print(
        "cost rejection recovery: same backend IDLE; "
        "subsequent executor query succeeded"
    )


def test_row_cap(executor: SafeQueryExecutor, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        executor,
        "_settings",
        executor._settings.model_copy(update={"execution_row_cap": 10}),
    )
    r = executor.execute("SELECT id FROM business.customers ORDER BY id")
    assert (
        r.success
        and r.effective_limit == 100
        and r.returned_row_count == 10
        and r.truncated
    )
    assert [row[0] for row in r.rows] == list(range(1, 11))
    print(
        "row cap: gate limit=",
        r.effective_limit,
        "runtime cap=10 returned=",
        r.returned_row_count,
        "truncated=",
        r.truncated,
    )
    small = executor.execute("SELECT id FROM business.customers LIMIT 5")
    assert small.success and small.returned_row_count == 5 and not small.truncated
    empty = executor.execute("SELECT id FROM business.customers LIMIT 0")
    assert empty.success and empty.returned_row_count == 0 and not empty.truncated


def test_timeout_cancel_and_reuse(executor: SafeQueryExecutor) -> None:
    with executor._pool._pool.connection() as conn:
        pid = conn.info.backend_pid
        with pytest.raises(psycopg.errors.QueryCanceled):
            with conn.transaction():
                conn.execute("SET TRANSACTION READ ONLY")
                conn.execute("SELECT set_config('statement_timeout','10',true)")
                # Test-only runtime control proof. The public gate still blocks it.
                conn.execute("SELECT pg_sleep(0.2)")
        assert conn.info.transaction_status == TransactionStatus.IDLE
    reuse(executor, pid)
    blocked = executor.execute("SELECT pg_sleep(0.2)")
    assert blocked.error and blocked.error.code == ErrorCode.GATE
    print(
        "timeout: PostgreSQL QueryCanceled; rollback IDLE; "
        "same backend reused successfully"
    )


def test_database_and_internal_failure_cleanup(
    executor: SafeQueryExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    with executor._pool._pool.connection() as conn:
        pid = conn.info.backend_pid
    r = executor.execute("SELECT 1 / (id-id) FROM business.customers")
    assert r.error and r.error.code == ErrorCode.DATABASE and not r.rows
    reuse(executor, pid)
    with monkeypatch.context() as m:

        def broken(value: object) -> Any:
            raise RuntimeError("secret_failure")

        m.setattr(module, "json_value", broken)
        r = executor.execute("SELECT id FROM business.customers")
        assert r.error and r.error.code == ErrorCode.INTERNAL and not r.rows
        assert "secret" not in r.model_dump_json()
    reuse(executor, pid)
    with monkeypatch.context() as m:

        def interrupt(value: object) -> Any:
            raise KeyboardInterrupt

        m.setattr(module, "json_value", interrupt)
        with pytest.raises(KeyboardInterrupt):
            executor.execute("SELECT id FROM business.customers")
    reuse(executor, pid)
    print(
        "database/internal/interruption recovery: same backend IDLE; "
        "subsequent executor query succeeded"
    )


def test_independent_role_denial(executor: SafeQueryExecutor) -> None:
    with executor._pool._pool.connection() as conn:
        pid = conn.info.backend_pid
        assert conn.execute("SELECT current_user").fetchone() == (QUERY_ROLE,)
        conn.execute("SET default_transaction_read_only=off")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conn.transaction():
                assert conn.execute("SHOW transaction_read_only").fetchone() == ("off",)
                conn.execute(
                    "INSERT INTO business.regions(id,name) VALUES(99999,'denied')"
                )
        for table in ("entries", "state"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conn.transaction():
                    conn.execute("SELECT * FROM catalog." + table)
    reuse(executor, pid)
    print(
        "query role:",
        QUERY_ROLE,
        "raw INSERT: InsufficientPrivilege; "
        "catalog entries/state: InsufficientPrivilege",
    )


def test_gate_rejection_no_checkout(
    executor: SafeQueryExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("rejected SQL reached pool")

    monkeypatch.setattr(executor._pool._pool, "connection", forbidden)
    r = executor.execute("DELETE FROM business.orders")
    assert r.error and r.error.code == ErrorCode.GATE
    print("DELETE: gate_rejected; pool checkouts=0; EXPLAIN=0; execution=0")


def test_closed_pool(executor: SafeQueryExecutor) -> None:
    instance = SafeQueryExecutor(
        executor._snapshot, executor._policy, executor._settings
    )
    r = instance.execute("SELECT 1")
    assert r.error and r.error.code == ErrorCode.POOL
    instance.close()


def test_acquisition_timeout(
    executor: SafeQueryExecutor, monkeypatch: pytest.MonkeyPatch
) -> None:
    pool = executor._pool._pool
    monkeypatch.setattr(pool, "timeout", 0.02)
    with pool.connection() as conn:
        pid = conn.info.backend_pid
        r = executor.execute("SELECT 1")
        assert r.error and r.error.code == ErrorCode.POOL and not r.rows
    reuse(executor, pid)
