"""Fake completions with the real AST gate, safe facade and local PostgreSQL."""

import json
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock

import psycopg
import pytest

from tests.generation.test_step6 import input_request
from tests.retry.test_unit import BAD, DELETE, GOOD
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Snapshot
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.execution import executor as execution_module
from text2sql.execution.models import ErrorCode
from text2sql.gate import validate
from text2sql.gate.policy import GatePolicy
from text2sql.llm.fake import FakeClient
from text2sql.retry import ExecutionGuidedRunner, prompt
from text2sql.retry.models import Category, RunResult, Status
from text2sql.seed.load import SetupSettings

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def snapshot() -> Snapshot:
    with psycopg.connect(SetupSettings().database_url.get_secret_value()) as conn:
        return introspect(conn)


@pytest.fixture
def executor(
    snapshot: Snapshot, gate_policy: GatePolicy
) -> Iterator[SafeQueryExecutor]:
    config = ExecutionSettings(execution_row_cap=3)
    with SafeQueryExecutor(snapshot, gate_policy, config) as instance:
        yield instance


def evidence(result: RunResult, client: FakeClient, executor_calls: int) -> None:
    print(
        json.dumps(
            {
                "status": result.status,
                "attempts": result.total_attempts,
                "retries_used": result.retries_used,
                "llm_calls": len(client.history),
                "executor_calls": executor_calls,
                "history": [
                    {
                        "index": attempt.attempt_index,
                        "candidate_sql": attempt.generation.candidate_sql
                        if attempt.generation
                        else None,
                        "failure": attempt.failure.model_dump(mode="json")
                        if attempt.failure
                        else None,
                        "retry_allowed": attempt.retry_allowed,
                        "correction": attempt.correction.model_dump()
                        if attempt.correction
                        else None,
                    }
                    for attempt in result.attempts
                ],
            }
        )
    )


@pytest.mark.parametrize(
    ("sqls", "status"),
    [
        ([GOOD], Status.SUCCESS),
        ([BAD, GOOD], Status.SUCCESS),
        ([BAD, BAD, GOOD], Status.SUCCESS),
        ([BAD, BAD, BAD], Status.EXHAUSTED),
        ([DELETE], Status.SECURITY),
        ([BAD, DELETE], Status.SECURITY),
        (["SELECT pg_sleep(1)"], Status.SECURITY),
        (["SELECT * FROM pg_catalog.pg_class"], Status.SECURITY),
        (
            [
                "SELECT id FROM business.customers c JOIN business.orders o "
                "ON c.id=o.customer_id",
                GOOD,
            ],
            Status.SUCCESS,
        ),
    ],
)
def test_every_candidate_reenters_gate(
    sqls: list[str],
    status: Status,
    executor: SafeQueryExecutor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    facade = MagicMock(wraps=executor.execute)
    gate = MagicMock(wraps=validate)
    builder = MagicMock(wraps=prompt.build)
    monkeypatch.setattr(executor, "execute", facade)
    monkeypatch.setattr(execution_module, "validate", gate)
    monkeypatch.setattr(prompt, "build", builder)
    sent_to_database: list[str] = []
    original = psycopg.ServerCursor.execute

    def track(cursor: Any, query: str, *args: Any, **kwargs: Any) -> Any:
        sent_to_database.append(query)
        return original(cursor, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.ServerCursor, "execute", track)
    if status != Status.SUCCESS:

        def forbidden(*args: Any, **kwargs: Any) -> Any:
            pytest.fail("Gate-rejected candidate reached database checkout")

        monkeypatch.setattr(executor._pool._pool, "connection", forbidden)
    client = FakeClient(sqls)
    result = ExecutionGuidedRunner(client, executor).run(input_request())
    assert result.status == status
    assert len(client.history) == facade.call_count == gate.call_count == len(sqls)
    assert [call.args[0] for call in gate.call_args_list] == sqls
    assert builder.call_count == len(sqls) - 1
    assert len(sent_to_database) == (1 if result.success else 0)
    assert all("DELETE" not in sql for sql in sent_to_database)
    if result.success:
        execution = result.final_execution
        assert execution and execution.returned_row_count == 3 and execution.truncated
        assert execution.effective_limit == 100
        assert result.safe_sql == sent_to_database[0]
    if status == Status.SECURITY:
        final = result.attempts[-1]
        assert final.failure and final.failure.category == Category.SECURITY
        assert not final.retry_allowed and final.correction is None
        assert not sent_to_database
    evidence(result, client, facade.call_count)
    print(
        f"Gate calls={gate.call_count}; "
        f"analytical execution calls={len(sent_to_database)}"
    )


def test_cost_retry(
    snapshot: Snapshot,
    gate_policy: GatePolicy,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = ExecutionSettings(execution_max_cost=0.05)
    with SafeQueryExecutor(snapshot, gate_policy, config) as executor:
        facade = MagicMock(wraps=executor.execute)
        gate = MagicMock(wraps=validate)
        monkeypatch.setattr(executor, "execute", facade)
        monkeypatch.setattr(execution_module, "validate", gate)
        client = FakeClient([GOOD, "SELECT 1"])
        result = ExecutionGuidedRunner(client, executor).run(input_request())
        assert result.success and result.retries_used == 1
        first = result.attempts[0]
        assert first.failure and first.failure.code == ErrorCode.COST
        assert first.failure.category == Category.CORRECTABLE
        assert result.final_execution and result.final_execution.rows == ((1,),)
        assert gate.call_count == facade.call_count == len(client.history) == 2
        evidence(result, client, facade.call_count)


def test_timeout_retry_uses_safe_facade(
    executor: SafeQueryExecutor,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = psycopg.ServerCursor.execute
    attempts = 0

    def cancel_once(cursor: Any, *args: Any, **kwargs: Any) -> Any:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise psycopg.errors.QueryCanceled("private-timeout-diagnostic")
        return original(cursor, *args, **kwargs)

    monkeypatch.setattr(psycopg.ServerCursor, "execute", cancel_once)
    client = FakeClient([GOOD, "SELECT 1"])
    result = ExecutionGuidedRunner(client, executor).run(input_request())
    assert result.success and attempts == 2
    assert (
        result.attempts[0].failure
        and result.attempts[0].failure.code == ErrorCode.TIMEOUT
    )
    assert "private-timeout-diagnostic" not in result.model_dump_json()
    assert all(
        "private-timeout-diagnostic" not in p.model_dump_json() for p in client.history
    )
    print(
        "Injected QueryCanceled through real facade: "
        "timeout -> retry -> PostgreSQL success"
    )
