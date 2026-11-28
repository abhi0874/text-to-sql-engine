import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from text2sql.api.app import create_app
from text2sql.api.models import ApiSettings
from text2sql.api.runtime import Runtime
from text2sql.audit.models import AuditDetails, Outcome
from text2sql.audit.repository import AuditRepository, AuditUnavailable
from text2sql.audit.setup import initialize
from text2sql.catalog.embeddings import CatalogSettings, FakeEmbedder
from text2sql.catalog.refresh import refresh
from text2sql.config import Settings
from text2sql.execution import SafeQueryExecutor
from text2sql.llm.fake import FakeClient
from text2sql.seed.load import APP_ROLE, QUERY_ROLE, SetupSettings, reset

pytestmark = pytest.mark.integration
GOOD = "SELECT id FROM business.customers ORDER BY id LIMIT 2"
BAD = "SELECT missing FROM business.customers"
DELETE = "DELETE FROM business.orders"


@pytest.fixture(scope="module", autouse=True)
def prepare() -> None:
    reset(SetupSettings())
    refresh(CatalogSettings(embedding_provider="fake", embedding_dimension=16))


def runtime_for(scripts: list[str]) -> tuple[Runtime, FakeClient]:
    client = FakeClient(scripts)
    runtime = Runtime(
        Settings(),
        configured=ApiSettings(
            embedding_provider="fake",
            embedding_dimension=16,
        ),
        client_factory=lambda: client,
    )
    return runtime, client


@pytest.mark.parametrize(
    "scripts,status,outcome,retries",
    [
        ([GOOD], 200, Outcome.SUCCESS, 0),
        ([BAD, GOOD], 200, Outcome.SUCCESS, 1),
        ([DELETE], 422, Outcome.SECURITY, 0),
        ([BAD, BAD, BAD], 422, Outcome.EXHAUSTED, 2),
        ([], 503, Outcome.PROVIDER, 0),
    ],
)
def test_query_http_persistence(
    scripts: list[str],
    status: int,
    outcome: Outcome,
    retries: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime, llm = runtime_for(scripts)
    pruning = MagicMock(wraps=runtime.prune)
    monkeypatch.setattr(runtime, "prune", pruning)
    execution_calls: list[str] = []
    analytical: list[str] = []
    identities = []
    original_execute = SafeQueryExecutor.execute
    original_cursor = psycopg.ServerCursor.execute

    def facade(executor: SafeQueryExecutor, sql: str) -> Any:
        execution_calls.append(sql)
        return original_execute(executor, sql)

    def cursor(cursor: Any, sql: str, *args: Any, **kwargs: Any) -> Any:
        analytical.append(sql)
        identities.append(
            cursor.connection.execute("SELECT current_user").fetchone()[0]
        )
        return original_cursor(cursor, sql, *args, **kwargs)

    monkeypatch.setattr(SafeQueryExecutor, "execute", facade)
    monkeypatch.setattr(psycopg.ServerCursor, "execute", cursor)
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json={"question": "Customer IDs"})
        assert response.status_code == status, response.text
        body = response.json()
        identifier = body["request_id"]
        assert response.headers["X-Request-ID"] == identifier
        page = http.get("/v1/audit", params={"limit": 100, "outcome": outcome.value})
        assert page.status_code == 200
        record = next(
            r for r in page.json()["records"] if r["request_id"] == identifier
        )
    assert pruning.call_count == 1
    assert len(llm.history) == retries + 1
    assert len(execution_calls) == len(scripts)
    assert len(analytical) == (1 if status == 200 else 0)
    assert record["question"] == "Customer IDs" and record["outcome"] == outcome.value
    assert record["completed_at"] and record["duration_ms"] >= 0
    details = record["details"]
    assert (
        details["retries_used"] == retries and len(details["attempts"]) == retries + 1
    )
    assert details["retrieved_tables"]
    if status == 200:
        assert identities == [QUERY_ROLE]
        assert body["rows"] == [[1], [2]] and body["row_count"] == 2
        assert body["safe_sql"] == details["safe_sql"] == analytical[0]
        assert body["candidate_sql"] == details["candidate_sql"] == GOOD
        assert details["validation"]["accepted"]
    if outcome == Outcome.SECURITY:
        assert details["validation"]["violations"][0]["code"] == "statement_not_allowed"
        assert details["attempts"][0]["correction_sha256"] is None
        assert not details["attempts"][0]["retry_allowed"]
    assert "raw_response" not in json.dumps(record)
    print(
        json.dumps(
            {
                "HTTP": response.status_code,
                "response": body,
                "audit": record,
                "pruning_calls": pruning.call_count,
                "LLM_calls": len(llm.history),
                "executor_calls": len(execution_calls),
                "analytical_executions": len(analytical),
                "execution_roles": identities,
            }
        )
    )


def test_schema_search_ready_without_model(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime, client = runtime_for([])

    def forbidden() -> Any:
        pytest.fail("Metadata/readiness tried to construct LLM")

    runtime.client_factory = forbidden
    embedder = FakeEmbedder()
    runtime.embedder_factory = lambda: embedder
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        schema = http.get("/v1/schema")
        assert schema.status_code == 200
        data = schema.json()
        assert len(data["tables"]) == 67
        assert {t["metadata"]["schema_name"] for t in data["tables"]} == {"business"}
        assert embedder.calls == 0
        ready = http.get("/ready")
        assert ready.status_code == 200 and embedder.calls == 0
        search = http.get("/v1/schema/search", params={"q": "customers", "top_k": 3})
        assert search.status_code == 200 and len(search.json()["results"]) == 3
        assert embedder.calls == 1 and not client.history
        print(
            json.dumps(
                {
                    "schema_HTTP": 200,
                    "fingerprint": data["schema_fingerprint"],
                    "business_tables": len(data["tables"]),
                    "ready": ready.json(),
                    "search_HTTP": 200,
                    "search": search.json(),
                    "LLM_calls": 0,
                }
            )
        )
        runtime.embedder_factory = lambda: FakeEmbedder(8)
        assert http.get("/v1/schema/search?q=customers").status_code == 503
        assert http.get("/ready").status_code == 503
        response = http.post("/v1/query", json={"question": "customers"})
        assert (
            response.status_code == 503 and response.json()["code"] == "pruning_failed"
        )
        record = runtime.audit.page(1).records[0]
        assert record.outcome == Outcome.PRUNING and not record.details.attempts
    print(
        "Incompatible embedding provenance: search/ready/query fail safely; LLM calls=0"
    )


@pytest.mark.parametrize("stage", ["start", "finish"])
def test_real_audit_failure_rows(stage: str, monkeypatch: pytest.MonkeyPatch) -> None:
    runtime, client = runtime_for([GOOD])
    spy = MagicMock(wraps=runtime.prune)
    monkeypatch.setattr(runtime, "prune", spy)
    monkeypatch.setattr(
        runtime.audit,
        stage,
        MagicMock(side_effect=RuntimeError("secret /private/path")),
    )
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json={"question": "incomplete test"})
    assert response.status_code == 503 and "secret" not in response.text
    identifier = UUID(response.json()["request_id"])
    with psycopg.connect(Settings().database_url.get_secret_value()) as conn:
        row = conn.execute(
            "SELECT outcome,completed_at FROM audit.requests WHERE request_id=%s",
            (identifier,),
        ).fetchone()
    if stage == "start":
        assert row is None and spy.call_count == len(client.history) == 0
    else:
        assert row == ("started", None) and len(client.history) == 1
    print(
        f"Audit {stage} failure HTTP 503; persisted state={row}; "
        f"LLM calls={len(client.history)}"
    )


def test_audit_role_grants_and_denials() -> None:
    settings = SetupSettings()
    repo = AuditRepository(settings)
    identifier = uuid4()
    question = "'); DROP TABLE business.orders; -- literal question"
    repo.start(identifier, question)
    repo.finish(identifier, Outcome.SUCCESS, AuditDetails(), 1.0)
    assert repo.page(1).records[0].question == question
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        assert conn.execute(
            "SELECT to_regclass('audit.requests') IS NOT NULL"
        ).fetchone() == (True,)
        for privilege in ["SELECT", "INSERT", "UPDATE"]:
            assert conn.execute(
                "SELECT has_table_privilege(%s,'audit.requests',%s)",
                (APP_ROLE, privilege),
            ).fetchone() == (True,)
        for privilege in ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"]:
            assert conn.execute(
                "SELECT has_table_privilege(%s,'audit.requests',%s)",
                (QUERY_ROLE, privilege),
            ).fetchone() == (False,)
        assert conn.execute(
            "SELECT has_schema_privilege(%s,'audit','CREATE')", (QUERY_ROLE,)
        ).fetchone() == (False,)
        assert conn.execute(
            "SELECT rolsuper,rolcreatedb,rolcreaterole,rolbypassrls "
            "FROM pg_roles WHERE rolname=%s",
            (APP_ROLE,),
        ).fetchone() == (False, False, False, False)
    with psycopg.connect(
        settings.query_database_url.get_secret_value(), autocommit=True
    ) as conn:
        conn.execute("SET default_transaction_read_only=off")
        for statement in [
            "SELECT * FROM audit.requests",
            "INSERT INTO audit.requests DEFAULT VALUES",
            "UPDATE audit.requests SET question='x'",
            "DELETE FROM audit.requests",
            "TRUNCATE audit.requests",
            "CREATE TABLE audit.forbidden(id int)",
        ]:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with conn.transaction():
                    conn.execute(statement)
    print(
        "Audit exists; app SELECT/INSERT/UPDATE proven; "
        "query SELECT/INSERT/UPDATE/DELETE/TRUNCATE/CREATE denied"
    )


def test_audit_pagination_and_reset() -> None:
    runtime, _ = runtime_for([])
    ids = [uuid4() for _ in range(4)]
    for identifier in ids:
        runtime.audit.start(identifier, "pagination")
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        first = http.get("/v1/audit?limit=2&outcome=started").json()
        second = http.get(
            "/v1/audit",
            params={"limit": 2, "outcome": "started", "before": first["next_cursor"]},
        ).json()
        assert [r["request_id"] for r in first["records"] + second["records"]] == [
            str(i) for i in reversed(ids)
        ]
        assert http.get("/v1/audit?limit=1000000").status_code == 422
        print(
            "Audit pagination: page sizes=2/2; newest-first keyset order; "
            "oversized limit HTTP 422"
        )
    settings = SetupSettings()
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        initialize(conn, APP_ROLE, QUERY_ROLE)
        count = conn.execute("SELECT count(*) FROM audit.requests").fetchone()
        assert count and count[0] > 0
        initialize(conn, APP_ROLE, QUERY_ROLE, clear=True)
    assert not runtime.audit.page().records
    with pytest.raises(AuditUnavailable):
        runtime.audit.finish(uuid4(), Outcome.SUCCESS, AuditDetails(), 1.0)
    with pytest.raises(AuditUnavailable):
        runtime.audit.finish(uuid4(), Outcome.STARTED, AuditDetails(), 1.0)
    with pytest.raises(ValueError):
        runtime.audit.page(101)


def test_concurrent_request_isolation() -> None:
    runtime = Runtime(
        Settings(),
        configured=ApiSettings(embedding_provider="fake", embedding_dimension=16),
        client_factory=lambda: FakeClient([BAD, GOOD]),
    )
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:

        def request(index: int) -> Any:
            return http.post("/v1/query", json={"question": f"Customer IDs {index}"})

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(request, range(2)))
    assert all(r.status_code == 200 for r in responses)
    assert len({r.json()["request_id"] for r in responses}) == 2
    assert all(
        r.json()["retries_used"] == 1 and len(r.json()["attempts"]) == 2
        for r in responses
    )
    identifiers = {UUID(r.json()["request_id"]) for r in responses}
    records = [
        r for r in runtime.audit.page(100).records if r.request_id in identifiers
    ]
    assert len(records) == 2 and {r.question for r in records} == {
        "Customer IDs 0",
        "Customer IDs 1",
    }


def test_query_pool_readiness_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime, _ = runtime_for([])
    monkeypatch.setattr(
        SafeQueryExecutor, "check_ready", MagicMock(side_effect=RuntimeError("private"))
    )
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.get("/ready")
    assert response.status_code == 503 and "private" not in response.text


def test_default_provider_and_schema_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    runtime = Runtime(
        Settings(),
        configured=ApiSettings(
            llm_provider="disabled", embedding_provider="fake", embedding_dimension=16
        ),
    )
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json={"question": "Customer IDs"})
        assert response.status_code == 503
        assert response.json()["code"] == "provider_failed"
    assert runtime.audit.page(1).records[0].outcome == Outcome.PROVIDER
    runtime, llm = runtime_for([GOOD])
    selected = runtime.prune("Customer IDs")
    monkeypatch.setattr(
        runtime,
        "prune",
        lambda _: selected.model_copy(update={"schema_fingerprint": "changed"}),
    )
    with TestClient(create_app(Settings(), runtime_factory=lambda _: runtime)) as http:
        response = http.post("/v1/query", json={"question": "Customer IDs"})
    assert response.status_code == 500 and not llm.history
    assert runtime.audit.page(1).records[0].outcome == Outcome.INTERNAL


def test_repository_wrong_role_and_duplicate_are_safe() -> None:
    setup = SetupSettings()
    repo = AuditRepository(Settings(database_url=setup.query_database_url))
    actions: list[Callable[[], object]] = [
        lambda: repo.start(uuid4(), "q"),
        lambda: repo.page(),
    ]
    for action in actions:
        with pytest.raises(AuditUnavailable, match="Audit storage unavailable"):
            action()
    repo = AuditRepository(Settings())
    identifier = uuid4()
    repo.start(identifier, "q")
    with pytest.raises(AuditUnavailable, match="Audit storage unavailable"):
        repo.start(identifier, "q")
