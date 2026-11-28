"""Online controls use mocked HTTP and disposable PostgreSQL."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from scripts.export_static import export
from text2sql.api.models import ApiSettings
from text2sql.config import Settings
from text2sql.llm.client import LLMError, Message, Request
from text2sql.llm.fake import FakeClient
from text2sql.online.app import create_app
from text2sql.online.quota import Limited, Quota
from text2sql.online.runtime import BudgetClient, FullRuntime, budget_factory
from text2sql.online.security import OnlineSettings, verify
from text2sql.seed.load import SetupSettings, reset


@pytest.fixture(scope="module")
def database() -> SetupSettings:
    settings = SetupSettings()
    reset(settings)
    return settings


@pytest.fixture
def quota(database: SetupSettings) -> Quota:
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("DROP SCHEMA IF EXISTS online CASCADE")
        conn.execute(Path("deploy/online/quota.sql").read_text())
    return Quota(Settings(database_url=database.database_url))


def configured() -> OnlineSettings:
    return OnlineSettings(
        online_live_enabled=True,
        online_free_tier_verified=True,
        online_audience_verified=True,
        online_platforms_verified=True,
        online_private_access_token="private-test-" + "x" * 32,
        online_origin="https://example.pages.dev",
        online_turnstile_secret="test-secret",
        online_visitor_secret="x" * 32,
        online_database_url="postgresql://text2sql_app:unused@ep-demo.neon.tech/text2sql_local?sslmode=verify-full",
        online_query_database_url="postgresql://text2sql_query:unused@ep-demo.neon.tech/text2sql_local?sslmode=verify-full",
    )


def test_disabled_has_no_provider_or_database() -> None:
    with TestClient(create_app(OnlineSettings())) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        assert (
            client.post(
                "/v1/query",
                json={"question": "Count customers", "turnstile_token": "x"},
            ).status_code
            == 503
        )
        for path in [
            "/v1/audit",
            "/v1/schema",
            "/v1/schema/search",
            "/docs",
            "/openapi.json",
        ]:
            assert client.get(path).status_code == 404
        response = client.post("/v1/query", content=b"x" * 16385)
        assert response.status_code == 413
        assert response.headers["x-content-type-options"] == "nosniff"
        assert client.post("/v1/query", json={"sql": "SELECT 1"}).status_code == 422


@pytest.mark.parametrize(
    "field,value",
    [
        ("online_free_tier_verified", False),
        ("online_audience_verified", False),
        ("online_platforms_verified", False),
        ("online_private_access_token", "short"),
        ("online_origin", "http://example.pages.dev"),
        ("online_origin", "https://example.pages.dev/path"),
        ("online_visitor_secret", "short"),
        (
            "online_database_url",
            "postgresql://text2sql_app:unused@ep-demo.neon.tech/text2sql_local?sslmode=require",
        ),
        (
            "online_query_database_url",
            "postgresql://owner:unused@ep-demo.neon.tech/text2sql_local?sslmode=verify-full",
        ),
        (
            "online_database_url",
            "postgresql://text2sql_app:unused@ep-demo-pooler.neon.tech/text2sql_local?sslmode=verify-full",
        ),
    ],
)
def test_configuration_fails_closed(field: str, value: object) -> None:
    values = configured().model_dump()
    values[field] = value
    with pytest.raises(ValidationError):
        OnlineSettings.model_validate(values)


@pytest.mark.parametrize(
    "payload,expected",
    [
        ({"success": True, "hostname": "example.pages.dev", "action": "query"}, True),
        ({"success": False}, False),
        ({"success": True, "hostname": "evil.example", "action": "query"}, False),
        ({"success": True, "hostname": "example.pages.dev", "action": "other"}, False),
        ([], False),
    ],
)
def test_turnstile(payload: object, expected: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "challenges.cloudflare.com"
        assert b"secret=test-secret" in request.content
        return httpx.Response(200, json=payload)

    assert verify(configured(), "token", httpx.MockTransport(handler)) is expected


def test_turnstile_transport_fail_closed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("sensitive", request=request)

    assert not verify(configured(), "token", httpx.MockTransport(handler))


def test_visitor_persistence_reset_and_global_submissions(
    quota: Quota, database: SetupSettings
) -> None:
    quota.submission("one")
    quota.submission("one")
    with pytest.raises(Limited):
        Quota(quota.settings).submission("one")
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("UPDATE online.usage SET day=day-1")
    quota.submission("one")
    for i in range(19):
        quota.submission(str(i))
    with pytest.raises(Limited):
        quota.submission("new")


def test_atomic_attempts_and_persistence(quota: Quota, database: SetupSettings) -> None:
    owner = uuid4()
    quota.begin("token", owner)

    def attempt(_: int) -> bool:
        try:
            Quota(quota.settings).attempt(owner)
            return True
        except Limited:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(20))) == 5
    with pytest.raises(Limited):
        Quota(quota.settings).attempt(owner)
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("UPDATE online.usage SET day=day-1")
    quota.attempt(owner)
    with pytest.raises(Limited):
        quota.attempt(uuid4())
    quota.finish(owner)


def test_concurrency_replay_crash_and_owner(quota: Quota) -> None:
    owner = uuid4()
    quota.begin("token", owner)
    with pytest.raises(Limited, match="busy"):
        Quota(quota.settings).begin("second", uuid4())
    quota.finish(uuid4())
    with pytest.raises(Limited):
        quota.begin("third", uuid4())
    quota.finish(owner)
    with pytest.raises(Limited, match="verification_reused"):
        quota.begin("token", uuid4())
    next_owner = uuid4()
    quota.begin("second", next_owner)
    quota.finish(next_owner)


def test_failed_outbound_attempts_count(quota: Quota) -> None:
    owner = uuid4()
    quota.begin("token", owner)
    fake = FakeClient([])
    client = BudgetClient(fake, quota, owner)
    request = Request(messages=(Message(role="user", content="question"),))
    for _ in range(5):
        with pytest.raises(LLMError):
            client.complete(request)
    with pytest.raises(LLMError, match="global_budget_unavailable"):
        client.complete(request)
    assert len(fake.history) == 5
    quota.finish(owner)


def test_api_real_gate_audit_and_safe_results(
    quota: Quota, database: SetupSettings
) -> None:
    fake = FakeClient(
        ["SELECT count(*) FROM business.customers", "DELETE FROM business.customers"]
    )

    def factory(q: Quota, owner: object) -> FullRuntime:
        from uuid import UUID

        assert isinstance(owner, UUID)
        return FullRuntime(
            Settings(database_url=database.database_url),
            configured=ApiSettings(
                database_url=database.database_url, llm_provider="gemini"
            ),
            client_factory=budget_factory(lambda: fake, q, owner),
        )

    with TestClient(
        create_app(
            configured(),
            quota=quota,
            runtime_factory=factory,
            verifier=lambda s, t: True,
        )
    ) as client:
        headers = {
            "Origin": "https://example.pages.dev",
            "Authorization": "Bearer private-test-" + "x" * 32,
        }
        rejected = client.post(
            "/v1/query", json={"question": "count", "turnstile_token": "a"}
        )
        assert rejected.status_code == 403
        assert client.get("/v1/audit", headers=headers).status_code == 404
        a = client.post(
            "/v1/query",
            headers=headers,
            json={"question": "How many customers?", "turnstile_token": "a"},
        )
        assert a.status_code == 200, a.text
        assert a.json()["schema_context"] == "full" and len(a.json()["rows"]) == 1
        assert a.json()["validation"]["accepted"] is True
        b = client.post(
            "/v1/query",
            headers=headers,
            json={"question": "Remove customers", "turnstile_token": "b"},
        )
        assert b.status_code == 422 and b.json()["code"] == "security_rejected"
        assert len(fake.history) == 2
        assert (
            client.post(
                "/v1/query",
                headers=headers,
                json={"question": "again", "turnstile_token": "c"},
            ).status_code
            == 429
        )
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        assert conn.execute("SELECT count(*) FROM business.customers").fetchone() == (
            120,
        )
        assert conn.execute(
            "SELECT count(*) FROM audit.requests WHERE outcome='security_rejected'"
        ).fetchone() == (1,)


def test_invalid_verification_and_replay(quota: Quota) -> None:
    with TestClient(
        create_app(configured(), quota=quota, verifier=lambda s, t: False)
    ) as client:
        response = client.post(
            "/v1/query",
            headers={
                "Origin": "https://example.pages.dev",
                "Authorization": "Bearer private-test-" + "x" * 32,
            },
            json={"question": "hello", "turnstile_token": "bad"},
        )
        assert (
            response.status_code == 403
            and response.json()["code"] == "verification_failed"
        )
    assert not hasattr(quota, "used")


def test_database_failure_blocks_before_verification(
    quota: Quota, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failed(visitor: str) -> None:
        raise RuntimeError("secret-password")

    monkeypatch.setattr(quota, "submission", failed)

    def forbidden(s: OnlineSettings, t: str) -> bool:
        raise AssertionError("Network attempted")

    with TestClient(
        create_app(configured(), quota=quota, verifier=forbidden)
    ) as client:
        r = client.post(
            "/v1/query",
            headers={
                "Origin": "https://example.pages.dev",
                "Authorization": "Bearer private-test-" + "x" * 32,
            },
            json={"question": "hello", "turnstile_token": "bad"},
        )
        assert r.status_code == 503 and "secret-password" not in r.text


def test_static_export(tmp_path: Path) -> None:
    export(tmp_path)
    data = json.loads(
        (tmp_path / "recordings.js").read_text().split(" = ", 1)[1].rstrip(";\n")
    )
    assert (
        data["bundle_sha256"]
        == "96c793edf80d7928dee7cfd21385583efc20d4a88ba05fa2cb6ac628c198c956"
    )
    assert set(data["records"]) == {"pruned-success", "security-block", "full-success"}
    assert "fetch(" not in (tmp_path / "app.js").read_text()
    assert (
        "innerHTML"
        not in (tmp_path / "app.js").read_text() + (tmp_path / "live.js").read_text()
    )
    assert '"api_base": ""' in (tmp_path / "config.js").read_text()
    assert all(
        x in (tmp_path / "index.html").read_text()
        for x in ["94.67%", "77.33%", "77.00%", "-17.33 pp", "-0.33 pp"]
    )
    assert hashlib.sha256(Path("recordings/index.json").read_bytes()).digest()
    with pytest.raises(ValueError):
        export(tmp_path, "http://evil.example", "key")
    with pytest.raises(ValueError):
        export(tmp_path, "https://example.onrender.com")
    export(tmp_path, "https://example.onrender.com", "public-key")
    assert "https://example.onrender.com" in (tmp_path / "_headers").read_text()


def test_begin_blocks_exhausted_budget_without_claiming_token(quota: Quota) -> None:
    owner = uuid4()
    quota.begin("first", owner)
    for _ in range(5):
        quota.attempt(owner)
    quota.finish(owner)
    with pytest.raises(Limited, match="daily_budget_exhausted"):
        quota.begin("second", uuid4())


def test_global_slot_is_atomic(quota: Quota) -> None:
    def begin(i: int) -> bool:
        try:
            Quota(quota.settings).begin(str(i), uuid4())
            return True
        except Limited:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(begin, range(16))) == 1


def test_retry_and_api_replay_accounting(quota: Quota, database: SetupSettings) -> None:
    from uuid import UUID

    fake = FakeClient(
        [
            "SELECT nonexistent_column FROM business.customers",
            "SELECT count(*) FROM business.customers",
        ]
    )

    def factory(q: Quota, owner: UUID) -> FullRuntime:
        return FullRuntime(
            Settings(database_url=database.database_url),
            configured=ApiSettings(
                database_url=database.database_url, llm_provider="gemini"
            ),
            client_factory=budget_factory(lambda: fake, q, owner),
        )

    with TestClient(
        create_app(
            configured(),
            quota=quota,
            runtime_factory=factory,
            verifier=lambda s, t: True,
        )
    ) as client:
        request = {"question": "How many customers?", "turnstile_token": "once"}
        headers = {
            "Origin": "https://example.pages.dev",
            "Authorization": "Bearer private-test-" + "x" * 32,
        }
        result = client.post("/v1/query", headers=headers, json=request)
        assert result.status_code == 200, result.text
        assert result.json()["retries_used"] == 1
        assert result.json()["rows"] == [[120]]
        repeated = client.post("/v1/query", headers=headers, json=request)
        assert repeated.status_code == 429
        assert repeated.json()["code"] == "verification_reused"
        assert len(fake.history) == 2
        assert client.get("/ready").status_code == 503  # Empty catalog fails closed.
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        assert conn.execute(
            "SELECT used FROM online.usage WHERE key='attempts'"
        ).fetchone() == (2,)
        assert conn.execute("SELECT owner FROM online.slot").fetchone() == (None,)


def test_provider_error_sanitized_and_no_fallback(
    quota: Quota, database: SetupSettings
) -> None:
    from uuid import UUID

    fake = FakeClient([])

    def factory(q: Quota, owner: UUID) -> FullRuntime:
        return FullRuntime(
            Settings(database_url=database.database_url),
            client_factory=budget_factory(lambda: fake, q, owner),
        )

    with TestClient(
        create_app(
            configured(),
            quota=quota,
            runtime_factory=factory,
            verifier=lambda s, t: True,
        )
    ) as client:
        r = client.post(
            "/v1/query",
            headers={
                "Origin": "https://example.pages.dev",
                "Authorization": "Bearer private-test-" + "x" * 32,
            },
            json={"question": "count", "turnstile_token": "one"},
        )
        assert r.status_code == 503 and r.json()["code"] == "provider_failed"
        assert "unused" not in r.text and "test-secret" not in r.text
        assert len(fake.history) == 1


def test_roles_and_refusal_to_reinitialize(
    quota: Quota, database: SetupSettings
) -> None:
    from scripts.neon_prepare import initialize, verify_role

    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        verify_role(conn, "text2sql_query")
        verify_role(conn, "text2sql_app")
        with pytest.raises(ValueError, match="nonempty"):
            initialize(conn, "", "one", "two")
    with psycopg.connect(database.query_database_url.get_secret_value()) as conn:
        assert conn.execute("SHOW default_transaction_read_only").fetchone() == ("on",)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT * FROM online.usage")


def test_chunked_body_limit() -> None:
    with TestClient(create_app(OnlineSettings())) as client:
        response = client.post("/v1/query", content=iter([b"x" * 10000, b"x" * 10000]))
        assert response.status_code == 413


@pytest.mark.asyncio
async def test_upload_deadline_and_secure_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from starlette.types import Message, Receive, Scope, Send

    from text2sql.online import boundary

    calls = iter([0.0, 11.0])
    monkeypatch.setattr(boundary, "monotonic", lambda: next(calls))
    messages: list[Message] = []

    async def receive() -> Message:
        await asyncio.sleep(30)
        return {"type": "http.request", "body": b""}

    async def send(message: Message) -> None:
        messages.append(message)

    async def application(scope: Scope, incoming: Receive, outgoing: Send) -> None:
        await incoming()
        raise AssertionError("Slow request must not reach work")

    await boundary.Boundary(application)({"type": "http"}, receive, send)
    assert messages[0]["status"] == 503
    assert (b"cache-control", b"no-store") in messages[0]["headers"]
    assert b"Slow request" not in messages[1]["body"]


def test_split_database_rejected() -> None:
    values = configured().model_dump()
    values["online_query_database_url"] = (
        "postgresql://text2sql_query:unused@different.neon.tech/text2sql_local?sslmode=verify-full"
    )
    with pytest.raises(ValidationError):
        OnlineSettings.model_validate(values)


def test_production_composition_uses_shared_mocked_gemini(
    quota: Quota, database: SetupSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib

    from text2sql.llm.gemini import GeminiClient

    module = importlib.import_module("text2sql.online.app")
    providers: list[GeminiClient] = []
    calls: list[httpx.Request] = []
    monkeypatch.setenv("GEMINI_API_KEY", "local-test-only")
    monkeypatch.setenv("GEMINI_MODEL", "offline-fixture")
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", "2")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "5")

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.host == "generativelanguage.googleapis.com"
        text = (
            "SELECT count(*) FROM business.customers"
            if len(calls) == 1
            else "DELETE FROM business.customers"
        )
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {"role": "model", "parts": [{"text": text}]},
                    }
                ]
            },
        )

    def provider() -> GeminiClient:
        client = GeminiClient(transport=httpx.MockTransport(handler))
        providers.append(client)
        return client

    monkeypatch.setattr(module, "GeminiClient", provider)
    # Test-only trusted injection; public settings reject local URLs.
    settings = configured().model_copy(
        update={
            "online_database_url": database.database_url,
            "online_query_database_url": database.query_database_url,
        }
    )
    with TestClient(create_app(settings, verifier=lambda s, t: True)) as client:
        assert client.get("/health").status_code == 200
        client.get("/ready")
        assert not providers and not calls
        for token, status in (("accepted", 200), ("blocked", 422)):
            response = client.post(
                "/v1/query",
                headers={
                    "Origin": settings.online_origin,
                    "Authorization": "Bearer private-test-" + "x" * 32,
                },
                json={"question": "Count customers", "turnstile_token": token},
            )
            assert response.status_code == status, response.text
            assert "local-test-only" not in response.text
        assert len(providers) == 1 and len(calls) == 2
    with pytest.raises(LLMError, match="provider_unavailable"):
        providers[0].complete(
            Request(messages=(Message(role="user", content="count"),))
        )


def test_export_refuses_accidental_private_files(tmp_path: Path) -> None:
    private = tmp_path / ".env"
    private.write_text("PRIVATE=local-fixture")
    with pytest.raises(ValueError, match="unexpected files"):
        export(tmp_path)
    assert private.read_text() == "PRIVATE=local-fixture"


def test_neon_verification_rejects_fake_catalog(database: SetupSettings) -> None:
    from scripts.neon_prepare import inspect
    from text2sql.catalog.descriptions import fixture_describer
    from text2sql.catalog.embeddings import CatalogSettings, FakeEmbedder
    from text2sql.catalog.refresh import refresh_connection

    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        refresh_connection(
            conn,
            CatalogSettings(database_url=database.database_url),
            fixture_describer(),
            FakeEmbedder(384),
        )
        with pytest.raises(ValueError, match="Approved embedding provenance"):
            inspect(conn)
        conn.rollback()


def test_redesign_schema_projection_and_assets(
    database: SetupSettings, tmp_path: Path
) -> None:
    from text2sql.catalog.introspection import introspect

    export(tmp_path)
    public_schema = json.loads(
        (tmp_path / "schema.js").read_text().split(" = ", 1)[1].rstrip(";\n")
    )
    with psycopg.connect(database.database_url.get_secret_value()) as conn:
        snapshot = introspect(conn)
    assert len(snapshot.tables) == len(public_schema) == 67
    for table in snapshot.tables:
        primary = table.primary_key.columns if table.primary_key else ()
        targets = {
            source: f"{fk.target_table}.{target}"
            for fk in table.foreign_keys
            for source, target in zip(fk.columns, fk.target_columns, strict=True)
        }
        assert public_schema[table.name] == [
            {
                "name": column.name,
                "type": column.type,
                **({"primary": True} if column.name in primary else {}),
                **(
                    {"references": targets[column.name]}
                    if column.name in targets
                    else {}
                ),
            }
            for column in table.columns
        ]
    for name in ("schema.js", "workspace.js", "theme.js", "app.js"):
        assert (tmp_path / name).read_bytes() == (Path("web") / name).read_bytes()
    for path in tmp_path.glob("*.js"):
        assert "innerHTML" not in path.read_text()
    headers = (tmp_path / "_headers").read_text()
    assert "unsafe-inline" not in headers and "unsafe-eval" not in headers
