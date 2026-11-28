import asyncio
import json
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.types import Message, Scope

from tests.generation.test_step6 import input_request
from tests.retry.test_unit import GOOD, failure, success
from text2sql.api.app import create_app
from text2sql.api.models import ApiSettings, QueryRequest
from text2sql.api.runtime import Runtime
from text2sql.api.service import outcome_for, summarize
from text2sql.audit.models import Outcome
from text2sql.audit.repository import AuditRepository
from text2sql.config import Settings
from text2sql.execution import SafeQueryExecutor
from text2sql.execution.models import ErrorCode, ExecutionFailure
from text2sql.gate.models import Code
from text2sql.llm.client import LLMError
from text2sql.llm.fake import FakeClient
from text2sql.retry import ExecutionGuidedRunner, RetryConfig

SECRET = "Traceback /Users/private postgresql://private password=sentinel psycopg.Error"


def mocked() -> tuple[MagicMock, FakeClient, MagicMock]:
    runtime = MagicMock(spec=Runtime)
    runtime.audit = MagicMock(spec=AuditRepository)
    runtime.prune.return_value = input_request().pruned_schema
    client = FakeClient([GOOD])
    executor = MagicMock(spec=SafeQueryExecutor)
    executor.execute.return_value = success()
    runtime.run.side_effect = ExecutionGuidedRunner(client, executor).run
    return runtime, client, executor


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": ""},
        {"question": "  "},
        {"question": 123},
        {"question": True},
        {"question": None},
        {"question": "x" * 4001},
        {"question": "q", "sql": "SELECT 1"},
        {"question": "q", "max_retries": 5},
    ],
)
def test_invalid_request(body: dict[str, Any]) -> None:
    runtime, client, executor = mocked()
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json=body)
    assert response.status_code == 422 and response.json()["code"] == "invalid_request"
    assert not runtime.audit.start.called and not runtime.prune.called
    assert not client.history and not executor.execute.called


def test_trim_and_configuration() -> None:
    assert QueryRequest(question="  q  ").question == "q"
    overrides: list[dict[str, Any]] = [
        {"catalog_schemas": ("audit",)},
        {"embedding_local_files_only": False},
    ]
    for override in overrides:
        with pytest.raises(ValidationError):
            ApiSettings(**override)


def test_audit_first_order_and_server_id() -> None:
    runtime, client, executor = mocked()
    events = []
    runtime.audit.start.side_effect = lambda *args: events.append("start")

    def pruning(*args: Any) -> Any:
        events.append("prune")
        return input_request().pruned_schema

    runtime.prune.side_effect = pruning
    original = runtime.run.side_effect

    def running(*args: Any) -> Any:
        events.append("run")
        return original(*args)

    runtime.run.side_effect = running
    runtime.audit.finish.side_effect = lambda *args: events.append("finish")
    supplied = str(uuid4())
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post(
            "/v1/query",
            json={"question": "Customer IDs"},
            headers={"X-Request-ID": supplied},
        )
    assert response.status_code == 200
    assert events == ["start", "prune", "run", "finish"]
    assert response.json()["request_id"] == response.headers["X-Request-ID"] != supplied
    assert UUID(response.json()["request_id"]).version == 4
    assert (
        len(client.history)
        == executor.execute.call_count
        == runtime.prune.call_count
        == 1
    )


@pytest.mark.parametrize("stage", ["start", "prune", "run", "finish"])
def test_lifecycle_failures(stage: str, caplog: pytest.LogCaptureFixture) -> None:
    runtime, client, executor = mocked()
    target = getattr(runtime.audit if stage in {"start", "finish"} else runtime, stage)
    target.side_effect = RuntimeError(SECRET)
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json={"question": "Customer IDs"})
    assert response.status_code == (500 if stage == "run" else 503)
    assert response.headers["X-Request-ID"] == response.json()["request_id"]
    assert SECRET not in response.text + caplog.text
    for marker in [
        "Traceback",
        "/Users/",
        "postgresql://",
        "password=",
        "psycopg.Error",
    ]:
        assert marker not in response.text + caplog.text
    if stage == "start":
        assert (
            runtime.prune.call_count
            == len(client.history)
            == executor.execute.call_count
            == 0
        )
        assert not runtime.audit.finish.called
        print("audit-start failure: HTTP 503; pruning/LLM/executor calls=0/0/0")
    elif stage == "prune":
        assert not runtime.run.called and not client.history
        assert runtime.audit.finish.call_args.args[1] == Outcome.PRUNING
    elif stage == "finish":
        assert len(client.history) == executor.execute.call_count == 1
        assert response.json()["code"] == "audit_unavailable"
        print(
            "audit-finalize failure: HTTP 503 after safe execution; no success response"
        )
    else:
        assert runtime.audit.finish.call_args.args[1] == Outcome.INTERNAL


@pytest.mark.parametrize(
    "error,expected",
    [
        (LLMError(SECRET), Outcome.PROVIDER),
        (ExecutionFailure(ErrorCode.POOL), Outcome.INFRASTRUCTURE),
    ],
)
def test_construction_failures(error: Exception, expected: Outcome) -> None:
    runtime, _, _ = mocked()
    runtime.run.side_effect = error
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json={"question": "q"})
    assert response.status_code == 503
    for marker in [
        "Traceback",
        "/Users/",
        "postgresql://",
        "password=",
        "psycopg.Error",
    ]:
        assert marker not in response.text
    assert runtime.audit.finish.call_args.args[1] == expected


@pytest.mark.parametrize(
    "sql,outcome,http_status",
    [
        ("plain prose", Outcome.GENERATION, 422),
        (GOOD, Outcome.INTERNAL, 500),
    ],
)
def test_error_mapping(sql: str, outcome: Outcome, http_status: int) -> None:
    executor = MagicMock(spec=SafeQueryExecutor)
    executor.execute.return_value = failure(ErrorCode.INTERNAL)
    result = ExecutionGuidedRunner(FakeClient([sql]), executor).run(input_request())
    assert outcome_for(result) == (outcome, http_status)
    executor.execute.return_value = failure(gate=Code.UNSUPPORTED)
    result = ExecutionGuidedRunner(FakeClient([GOOD]), executor).run(input_request())
    assert outcome_for(result) == (Outcome.EXECUTION, 422)


@pytest.mark.parametrize(
    "method,path",
    [
        ("schema", "/v1/schema"),
        ("search", "/v1/schema/search?q=customers"),
        ("ready", "/ready"),
    ],
)
def test_safe_dependency_failures(method: str, path: str) -> None:
    runtime, _, _ = mocked()
    getattr(runtime, method).side_effect = RuntimeError(SECRET)
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.get(path)
    assert response.status_code == 503 and SECRET not in response.text


def test_audit_read_and_unexpected_failure() -> None:
    runtime, _, _ = mocked()
    runtime.audit.page.side_effect = RuntimeError(SECRET)
    with TestClient(
        create_app(Settings(), runtime_factory=lambda _: runtime),
        raise_server_exceptions=False,
    ) as http:
        assert http.get("/v1/audit").status_code == 503
        # A response validation defect must also have a sanitized fallback.
        runtime.schema.return_value = {"secret": SECRET}
        response = http.get("/v1/schema")
        assert response.status_code == 500 and SECRET not in response.text
        malformed = http.post(
            "/v1/query", content=SECRET, headers={"content-type": "application/json"}
        )
        assert malformed.status_code == 422 and SECRET not in malformed.text


@pytest.mark.parametrize("declared", [None, "1", "20000", "invalid"])
def test_streamed_body_limit(declared: str | None) -> None:
    runtime, client, executor = mocked()
    app = create_app(Settings(), runtime_factory=lambda _: runtime)
    body = b'{"question":"q"}' + b" " * 20000
    messages: list[Message] = [
        {
            "type": "http.request",
            "body": body[i : i + 2048],
            "more_body": i + 2048 < len(body),
        }
        for i in range(0, len(body), 2048)
    ]
    sent: list[Message] = []

    async def receive() -> Message:
        return messages.pop(0)

    async def send(message: Message) -> None:
        sent.append(message)

    headers = [(b"content-type", b"application/json")]
    if declared is not None:
        headers.append((b"content-length", declared.encode()))
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/query",
        "raw_path": b"/v1/query",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("test", 1),
        "server": ("test", 80),
    }
    with TestClient(app):
        asyncio.run(app(scope, receive, send))
    assert sent[0]["status"] == 413
    assert not runtime.audit.start.called and not runtime.prune.called
    assert not client.history and not executor.execute.called
    print(
        f"Oversized streamed body Content-Length={declared}: HTTP 413; orchestration=0"
    )


def test_disconnect_and_declared_size() -> None:
    runtime, _, _ = mocked()
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post(
            "/v1/query", content=b"{}", headers={"Content-Length": "99999"}
        )
        assert response.status_code == 413 and not runtime.audit.start.called
    from text2sql.api.middleware import BodyLimit

    called = []

    async def inner(scope: Scope, receive: Any, send: Any) -> None:
        called.append(True)

    async def disconnected() -> Message:
        return {"type": "http.disconnect"}

    asyncio.run(BodyLimit(inner)({"type": "http"}, disconnected, MagicMock()))
    assert not called


@pytest.mark.parametrize(
    "path",
    [
        "/v1/schema/search?q=",
        "/v1/schema/search?q=%20",
        "/v1/schema/search?q=x&top_k=21",
        "/v1/schema/search?q=" + "x" * 4001,
        "/v1/audit?limit=1000000",
        "/v1/audit?before=bad",
        "/v1/audit?outcome=bad",
    ],
)
def test_bounded_parameters(path: str) -> None:
    runtime, _, _ = mocked()
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        assert http.get(path).status_code == 422
    assert not runtime.search.called and not runtime.audit.page.called


def test_openapi() -> None:
    runtime, _, _ = mocked()
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        result = http.get("/openapi.json")
        assert result.status_code == 200
        schema = result.json()
        assert set(schema["paths"]) == {
            "/v1/query",
            "/v1/schema",
            "/v1/schema/search",
            "/v1/audit",
            "/health",
            "/ready",
        }
        assert "QueryResponse" in schema["components"]["schemas"]
        print("OpenAPI:", json.dumps(sorted(schema["paths"])))


@pytest.mark.parametrize(
    "code", [ErrorCode.COST, ErrorCode.TIMEOUT, ErrorCode.DATABASE, ErrorCode.POOL]
)
def test_execution_failure_summary(code: ErrorCode) -> None:
    executor = MagicMock(spec=SafeQueryExecutor)
    executor.execute.return_value = failure(code)
    result = ExecutionGuidedRunner(
        FakeClient([GOOD]), executor, RetryConfig(max_retries=0)
    ).run(input_request())
    details = summarize(result, ("business.customers",))
    assert details.validation.accepted and details.safe_sql is None
    assert details.error_code == code.value
    if code in {ErrorCode.DATABASE, ErrorCode.POOL}:
        assert outcome_for(result) == (Outcome.INFRASTRUCTURE, 503)


def test_middleware_replays_once() -> None:
    from text2sql.api.middleware import BodyLimit

    incoming: list[Message] = [
        {"type": "http.request", "body": b"a", "more_body": True},
        {"type": "http.request", "body": b"b", "more_body": False},
        {"type": "http.disconnect"},
    ]

    async def receive() -> Message:
        return incoming.pop(0)

    async def inner(scope: Scope, receive: Any, send: Any) -> None:
        assert (await receive())["body"] == b"ab"
        assert (await receive())["type"] == "http.disconnect"

    asyncio.run(BodyLimit(inner)({"type": "http"}, receive, MagicMock()))
