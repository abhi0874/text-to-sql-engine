import os
from pathlib import Path

import pytest
from hypothesis import settings

from text2sql.catalog.models import Column, Snapshot, Table
from text2sql.gate.policy import GatePolicy, load_policy
from text2sql.seed.dataset import tables

settings.register_profile("gate-default", max_examples=50, deadline=500)
settings.register_profile("gate-acceptance", max_examples=500, deadline=500)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "gate-default"))


def pytest_collection_finish(session: pytest.Session) -> None:
    if os.environ.get("TEXT2SQL_OFFLINE_TESTS") != "1":
        return
    live = [
        item.nodeid
        for item in session.items
        if "tests/live/" in item.nodeid
        or any(marker.name.startswith("live_") for marker in item.iter_markers())
    ]
    if live:
        raise pytest.UsageError("Offline suite selected live provider tests")


@pytest.fixture(scope="session")
def gate_policy() -> GatePolicy:
    return load_policy(Path("policies/gate.yaml"))


@pytest.fixture(scope="session")
def gate_snapshot() -> Snapshot:
    # Offline structural fixture. Integration tests independently use introspect().
    return Snapshot(
        database="offline-fixture",
        tables=tuple(
            Table(
                schema_name="business",
                name=t.name,
                columns=tuple(
                    Column(name=name, type="integer", nullable=False, position=i + 1)
                    for i, name in enumerate(t.columns)
                ),
            )
            for t in tables()
        ),
    )


@pytest.fixture(autouse=True)
def block_live_gemini_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    # Default suite cannot send Gemini requests. MockTransport does not use this.
    import httpx

    original = httpx.HTTPTransport.handle_request

    def guarded(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host == "generativelanguage.googleapis.com":
            raise AssertionError("Live Gemini transport forbidden in default tests")
        if os.environ.get("TEXT2SQL_OFFLINE_TESTS") == "1":
            raise AssertionError("Real HTTP transport forbidden in offline tests")
        return original(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", guarded)
