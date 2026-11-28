"""Offline security tests: socket peers, private access, replay and free deployment."""

import hashlib
import importlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.online.test_online import configured
from tests.online.test_online import database as database
from tests.online.test_online import quota as quota
from text2sql.api.models import QueryResponse
from text2sql.audit.models import Outcome
from text2sql.config import Settings
from text2sql.llm.fake import FakeClient
from text2sql.online.app import create_app
from text2sql.online.quota import Limited, Quota
from text2sql.online.runtime import FullRuntime, budget_factory
from text2sql.online.security import peer_identity, private_access, verify
from text2sql.seed.load import SetupSettings

HEADERS = {
    "Origin": "https://example.pages.dev",
    "Authorization": "Bearer private-test-" + "x" * 32,
}


def fake_app(q: Quota, db: SetupSettings) -> tuple[FastAPI, FakeClient]:
    fake = FakeClient(["SELECT count(*) FROM business.customers"] * 20)

    def factory(ledger: Quota, owner: UUID) -> FullRuntime:
        return FullRuntime(
            Settings(database_url=db.database_url),
            client_factory=budget_factory(lambda: fake, ledger, owner),
        )

    return create_app(
        configured(), quota=q, runtime_factory=factory, verifier=lambda s, t: True
    ), fake


@pytest.mark.parametrize(
    "left,right",
    [
        ("2001:db8::1", "2001:0db8:0:0:0:0:0:1"),
        ("2001:DB8::a", "2001:db8::A"),
        ("192.0.2.1", "::ffff:192.0.2.1"),
        ("192.0.2.1", "::ffff:c000:201"),
        (None, "not-an-address"),
        ("", "192.0.2.01"),
        ("[2001:db8::1]", "2001:db8::1%arbitrary-zone"),
    ],
)
def test_peer_normalization(left: str | None, right: str | None) -> None:
    value = peer_identity(left, "secret")
    assert value == peer_identity(right, "secret")
    assert len(value) == 64
    assert value != peer_identity(left, "different-secret")


@pytest.mark.parametrize(
    "forwarded",
    [
        {},
        {"X-Forwarded-For": "198.51.100.5"},
        {"X-Forwarded-For": "198.51.100.5, 192.0.2.99, 10.0.0.1"},
        {"X-Forwarded-For": "[malformed,, unknown"},
        {"X-Forwarded-For": "2001:db8::f, 10.0.0.1"},
        {"Forwarded": 'for="[2001:db8::1]";proto=https', "X-Real-IP": "192.0.2.7"},
        {
            "CF-Connecting-IP": "192.0.2.7",
            "CF-Connecting-IPv6": "2001:db8::1",
            "True-Client-IP": "192.0.2.8",
            "CF-Ray": "untrusted",
            "CF-IPCountry": "IN",
        },
    ],
)
def test_forwarded_headers_cannot_reset_peer_quota(
    forwarded: dict[str, str], quota: Quota, database: SetupSettings
) -> None:
    app, fake = fake_app(quota, database)
    with TestClient(app, client=("203.0.113.40", 50000)) as client:
        for i in range(3):
            r = client.post(
                "/v1/query",
                headers={**HEADERS, **forwarded},
                json={"question": "Count customers", "turnstile_token": str(i)},
            )
            assert r.status_code == (200 if i < 2 else 429), r.text
        # A new forged chain still refers to the same real socket peer.
        assert (
            client.post(
                "/v1/query",
                headers={**HEADERS, "X-Forwarded-For": "1.2.3.4"},
                json={"question": "count", "turnstile_token": "new"},
            ).status_code
            == 429
        )
    assert len(fake.history) == 2


@pytest.mark.parametrize(
    "peers",
    [
        ("203.0.113.1", "203.0.113.2"),
        ("2001:db8::1", "2001:db8::2"),
    ],
)
def test_distinct_real_socket_addresses_have_distinct_buckets(
    peers: tuple[str, str], quota: Quota, database: SetupSettings
) -> None:
    app, fake = fake_app(quota, database)
    for peer in peers:
        with TestClient(app, client=(peer, 12345)) as client:
            for i in range(3):
                r = client.post(
                    "/v1/query",
                    headers=HEADERS,
                    json={"question": "count", "turnstile_token": f"{peer}-{i}"},
                )
                assert r.status_code == (200 if i < 2 else 429), r.text
    assert len(fake.history) == 4


def test_equivalent_addresses_cannot_double_allowance(
    quota: Quota, database: SetupSettings
) -> None:
    app, fake = fake_app(quota, database)
    for i, peer in enumerate(("192.0.2.1", "::ffff:192.0.2.1", "::ffff:c000:201")):
        with TestClient(app, client=(peer, 12345)) as client:
            r = client.post(
                "/v1/query",
                headers=HEADERS,
                json={"question": "count", "turnstile_token": str(i)},
            )
            assert r.status_code == (200 if i < 2 else 429)
    assert len(fake.history) == 2


def test_simulated_cloudflare_render_chain_is_conservatively_shared(
    quota: Quota, database: SetupSettings
) -> None:
    app, fake = fake_app(quota, database)
    # Actual platform headers are unverified. Even plausible chains are ignored.
    with TestClient(app, client=("10.0.0.9", 8080)) as client:
        for i in range(3):
            address = f"203.0.113.{i + 1}"
            r = client.post(
                "/v1/query",
                headers={
                    **HEADERS,
                    "X-Forwarded-For": address + ", 192.0.2.50",
                    "CF-Connecting-IP": address,
                    "X-Forwarded-Proto": "https",
                },
                json={"question": "count", "turnstile_token": str(i)},
            )
            assert r.status_code == (200 if i < 2 else 429)
    assert len(fake.history) == 2


def test_global_budget_survives_different_peers_and_app_restart(
    quota: Quota, database: SetupSettings
) -> None:
    app, fake = fake_app(quota, database)
    for i in range(6):
        if i == 5:
            app, after_restart = fake_app(Quota(quota.settings), database)
        with TestClient(app, client=(f"203.0.113.{i + 1}", 12345)) as client:
            r = client.post(
                "/v1/query",
                headers=HEADERS,
                json={"question": "count", "turnstile_token": str(i)},
            )
            assert r.status_code == (200 if i < 5 else 429), r.text
            if i == 5:
                assert r.json()["code"] == "daily_budget_exhausted"
    assert len(fake.history) == 5 and not after_restart.history


@pytest.mark.parametrize("authorization", [None, "", "Bearer wrong", "Basic invalid"])
def test_private_access_blocks_before_database_or_verification(
    authorization: str | None, quota: Quota, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(visitor: str) -> None:
        pytest.fail("Unauthorized request reached the database")

    monkeypatch.setattr(quota, "submission", forbidden)
    app = create_app(
        configured(),
        quota=quota,
        verifier=lambda s, t: pytest.fail("Unauthorized verification"),
    )
    headers = {"Origin": HEADERS["Origin"]}
    if authorization is not None:
        headers["Authorization"] = authorization
    with TestClient(app) as client:
        r = client.post(
            "/v1/query",
            headers=headers,
            json={"question": "count", "turnstile_token": "token"},
        )
        assert r.status_code == 403 and r.json()["code"] == "private_access_required"
        assert "private-test-" not in r.text
    assert not private_access(configured(), "Bearer 🗝")


def test_concurrent_replay_calls_provider_once(
    quota: Quota, database: SetupSettings
) -> None:
    fake = FakeClient(["SELECT count(*) FROM business.customers"] * 2)
    barrier = Barrier(2)

    def factory(q: Quota, owner: UUID) -> FullRuntime:
        return FullRuntime(
            Settings(database_url=database.database_url),
            client_factory=budget_factory(lambda: fake, q, owner),
        )

    def verification(_: object, token: str) -> bool:
        barrier.wait(timeout=5)
        return True  # Simulate Siteverify convergence returning success twice.

    app = create_app(
        configured(), quota=quota, runtime_factory=factory, verifier=verification
    )

    def submit(i: int) -> int:
        with TestClient(app, client=(f"203.0.113.{i + 1}", 12345)) as client:
            return client.post(
                "/v1/query",
                headers=HEADERS,
                json={"question": "count", "turnstile_token": "same-token"},
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [200, 429]
    assert len(fake.history) == 1
    fresh, unused = fake_app(Quota(quota.settings), database)
    with TestClient(fresh, client=("203.0.113.99", 12345)) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "same-token"},
        )
        assert r.status_code == 429 and r.json()["code"] == "verification_reused"
    assert not unused.history
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        assert conn.execute("SELECT hash FROM online.tokens").fetchall() == [
            (hashlib.sha256(b"same-token").hexdigest(),)
        ]
        assert conn.execute(
            "SELECT used FROM online.usage WHERE key='attempts'"
        ).fetchone() == (1,)


@pytest.mark.parametrize(
    "error", ["timeout-or-duplicate", "invalid-input-response", "internal-error"]
)
def test_turnstile_expiry_or_service_failure_never_reaches_generation(
    error: str, quota: Quota, database: SetupSettings
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"success": False, "error-codes": [error]})

    app = create_app(
        configured(),
        quota=quota,
        verifier=lambda s, t: verify(s, t, httpx.MockTransport(handler)),
    )
    with TestClient(app) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "expired"},
        )
        assert r.status_code == 403 and r.json()["code"] == "verification_failed"
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        assert conn.execute(
            "SELECT count(*) FROM online.usage WHERE key='attempts'"
        ).fetchone() == (0,)
        assert conn.execute("SELECT count(*) FROM online.tokens").fetchone() == (0,)


@pytest.mark.parametrize(
    "status,body", [(503, b"secret error"), (200, b"not json"), (302, b"")]
)
def test_turnstile_http_failure(status: int, body: bytes) -> None:
    assert not verify(
        configured(),
        "token",
        httpx.MockTransport(
            lambda request: httpx.Response(
                status, content=body, headers={"Location": "https://untrusted.example"}
            )
        ),
    )


def test_large_response_rejected_and_slot_released(
    quota: Quota, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = importlib.import_module("text2sql.online.app")

    def huge(runtime: FullRuntime, question: str, owner: UUID) -> QueryResponse:
        return QueryResponse(
            request_id=owner,
            outcome=Outcome.SUCCESS,
            columns=("large",),
            rows=(("x" * 1_048_576,),),
        )

    monkeypatch.setattr(module, "query", huge)
    with TestClient(
        create_app(configured(), quota=quota, verifier=lambda s, t: True)
    ) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "one"},
        )
        assert r.status_code == 503 and r.json()["code"] == "response_too_large"
    owner = uuid4()
    quota.begin("next", owner)
    quota.finish(owner)


def test_failed_slot_release_stays_closed(
    quota: Quota, database: SetupSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, fake = fake_app(quota, database)

    def failed(owner: UUID) -> None:
        raise RuntimeError("private-database-detail")

    monkeypatch.setattr(quota, "finish", failed)
    with TestClient(app) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "one"},
        )
        assert r.status_code == 503 and "private-database-detail" not in r.text
    assert len(fake.history) == 1
    with pytest.raises(Limited, match="busy"):
        Quota(quota.settings).begin("two", uuid4())


def test_request_connections_are_closed(quota: Quota, database: SetupSettings) -> None:
    app, _ = fake_app(quota, database)
    with TestClient(app) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "one"},
        )
        assert r.status_code == 200
    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        assert conn.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
            "AND usename IN ('text2sql_app','text2sql_query')"
        ).fetchone() == (0,)


def test_deployment_recipe_has_no_paid_resources_or_live_activation() -> None:
    recipe = yaml.safe_load(Path("deploy/online/render.yaml").read_text())
    assert set(recipe) == {"services"}
    assert len(recipe["services"]) == 1
    service = recipe["services"][0]
    assert service["type"] == "web" and service["plan"] == "free"
    assert service["autoDeployTrigger"] == "off"
    assert set(service) <= {
        "type",
        "name",
        "runtime",
        "plan",
        "dockerfilePath",
        "dockerContext",
        "autoDeployTrigger",
        "healthCheckPath",
        "envVars",
    }
    env = {v["key"]: v["value"] for v in service["envVars"]}
    for key in (
        "ONLINE_LIVE_ENABLED",
        "ONLINE_FREE_TIER_VERIFIED",
        "ONLINE_AUDIENCE_VERIFIED",
        "ONLINE_PLATFORMS_VERIFIED",
    ):
        assert env[key] == "false"
    assert not any(
        key in env
        for key in ("GEMINI_API_KEY", "GEMINI_MODEL", "ONLINE_PRIVATE_ACCESS_TOKEN")
    )
    # Explicit server configuration wins over environment proxy defaults.
    import runpy
    from unittest.mock import patch

    with patch("uvicorn.run") as run:
        runpy.run_path("deploy/online/start.py", run_name="__main__")
    assert run.call_args.kwargs["proxy_headers"] is False
    assert run.call_args.kwargs["workers"] == 1


def test_missing_peer_is_rejected(quota: Quota, database: SetupSettings) -> None:
    from starlette.types import Receive, Scope, Send

    app, fake = fake_app(quota, database)

    async def no_peer(scope: Scope, receive: Receive, send: Send) -> None:
        await app({**scope, "client": None}, receive, send)

    with TestClient(no_peer) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "token"},
        )
        assert r.status_code == 403
    assert not fake.history


def test_malformed_peers_share_fallback_bucket(
    quota: Quota, database: SetupSettings
) -> None:
    app, fake = fake_app(quota, database)
    for i, peer in enumerate(("unknown-one", "unknown-two", "[broken")):
        with TestClient(app, client=(peer, 12345)) as client:
            r = client.post(
                "/v1/query",
                headers=HEADERS,
                json={"question": "count", "turnstile_token": str(i)},
            )
            assert r.status_code == (200 if i < 2 else 429)
    assert len(fake.history) == 2


def test_readiness_recovers_without_llm(quota: Quota, database: SetupSettings) -> None:
    from text2sql.catalog.descriptions import fixture_describer
    from text2sql.catalog.embeddings import CatalogSettings, FakeEmbedder
    from text2sql.catalog.refresh import refresh_connection

    with psycopg.connect(database.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("TRUNCATE catalog.entries, catalog.state")
    app, fake = fake_app(quota, database)
    with TestClient(app) as client:
        assert client.get("/ready").status_code == 503
        with psycopg.connect(
            database.bootstrap_database_url.get_secret_value()
        ) as conn:
            refresh_connection(
                conn,
                CatalogSettings(database_url=database.database_url),
                fixture_describer(),
                FakeEmbedder(),
            )
        assert client.get("/ready").status_code == 200
    assert not fake.history


def test_online_timeout_upper_bound_prevents_provider_creation(
    quota: Quota, database: SetupSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = importlib.import_module("text2sql.online.app")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test-only")
    monkeypatch.setenv("GEMINI_MODEL", "offline-fixture")
    monkeypatch.setenv("GEMINI_TIMEOUT_SECONDS", "31")

    def forbidden() -> None:
        pytest.fail("Provider constructed despite excessive timeout")

    monkeypatch.setattr(module, "GeminiClient", forbidden)
    settings = configured().model_copy(
        update={
            "online_database_url": database.database_url,
            "online_query_database_url": database.query_database_url,
        }
    )
    with TestClient(create_app(settings, verifier=lambda s, t: True)) as client:
        r = client.post(
            "/v1/query",
            headers=HEADERS,
            json={"question": "count", "turnstile_token": "token"},
        )
        assert r.status_code == 500 and "offline-test-only" not in r.text
