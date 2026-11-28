"""Recording integrity, read-only isolation and presentation contracts."""

import builtins
import json
import socket
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from text2sql.api.app import create_app
from text2sql.catalog.embeddings import SentenceEmbedder
from text2sql.demo.replay import ROOT, Session, digest, load_bundle
from text2sql.execution import SafeQueryExecutor
from text2sql.llm.ollama import OllamaClient


def forbidden(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError("Replay attempted forbidden runtime activity")


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(OllamaClient, "complete", forbidden)
    monkeypatch.setattr(SafeQueryExecutor, "execute", forbidden)
    monkeypatch.setattr(SentenceEmbedder, "embed", forbidden)
    original = builtins.__import__

    def guarded(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.startswith(("sentence_transformers", "transformers", "torch")):
            raise ImportError("Model libraries unavailable")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    return TestClient(create_app())


def test_offline_routes(offline: TestClient) -> None:
    with offline as client:
        listing = client.get("/v1/demo/sessions")
        assert listing.status_code == 200
        sessions, sha = load_bundle()
        assert listing.json()["bundle_sha256"] == sha
        assert len(listing.json()["sessions"]) == 3
        for identity, session in sessions.items():
            response = client.get("/v1/demo/sessions/" + identity)
            assert response.status_code == 200
            assert response.json() == session.model_dump(mode="json")
        for path in ("/demo", "/demo/assets/style.css", "/demo/assets/app.js"):
            assert client.get(path).status_code == 200
        assert (
            client.post("/v1/demo/sessions", json={"sql": "SELECT 1"}).status_code
            == 405
        )


@pytest.mark.parametrize(
    "identity",
    [
        "missing",
        "%2e%2e",
        "../index.json",
        "%2e%2e%2findex.json",
        "%252e%252e%252findex.json",
        "%2fetc%2fpasswd",
        "a%5cb",
        "a/b",
    ],
)
def test_unknown_and_traversal(offline: TestClient, identity: str) -> None:
    with offline as client:
        assert client.get("/v1/demo/sessions/" + identity).status_code == 404
        assert client.get("/demo/assets/" + identity).status_code == 404


def test_recordings_and_privacy() -> None:
    sessions, sha = load_bundle()
    assert len(sha) == 64
    assert {s.recording_type for s in sessions.values()} == {
        "pruned_success",
        "security_block",
        "full_success",
    }
    assert load_bundle()[1] == sha
    for s in sessions.values():
        data = s.model_dump(mode="json")
        assert digest(data) == digest(json.loads(json.dumps(data)))
        text = json.dumps(data).lower()
        for secret in (
            "postgresql://",
            "password=",
            "/users/",
            "/home/",
            "api_key",
            "database_url",
            "traceback",
        ):
            assert secret not in text
        assert s.retry_count == 0
        if s.validation_outcome == "blocked":
            assert not s.executed and not s.retry_allowed and not s.rows


@pytest.mark.parametrize(
    "change",
    [
        {"version": "unknown"},
        {"row_count": 99},
        {"recording_type": "unknown"},
        {"session_id": "../x"},
        {"question": ""},
        {"unexpected": "secret"},
    ],
)
def test_invalid_recording(change: dict[str, object]) -> None:
    s = next(iter(load_bundle()[0].values())).model_dump(mode="json")
    s.update(change)
    with pytest.raises(ValidationError):
        Session.model_validate(s)


@pytest.mark.parametrize(
    "field,value",
    [
        ("executed", True),
        ("retry_allowed", True),
        ("final_safe_sql", "SELECT 1"),
        ("violations", []),
        ("columns", ["x"]),
    ],
)
def test_blocked_cannot_execute(field: str, value: object) -> None:
    s = next(s for s in load_bundle()[0].values() if s.validation_outcome == "blocked")
    data = s.model_dump(mode="json")
    data[field] = value
    with pytest.raises(ValidationError):
        Session.model_validate(data)


def test_tamper_detection(tmp_path: Path) -> None:
    for p in (ROOT / "recordings").glob("*.json"):
        (tmp_path / p.name).write_bytes(p.read_bytes())
    index = json.loads((tmp_path / "index.json").read_text())
    identity = index["sessions"][0]["session_id"]
    p = tmp_path / (identity + ".json")
    data = json.loads(p.read_text())
    data["title"] += " modified"
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="integrity"):
        load_bundle(tmp_path)


def test_ui_safe_rendering_and_metrics(offline: TestClient) -> None:
    with offline as client:
        html = client.get("/demo")
        assert "script-src 'self'" in html.headers["content-security-policy"]
        text = html.text
        for value in (
            "94.67%",
            "77.33%",
            "77.00%",
            "-17.33",
            "-0.33",
            "20.02",
            "9.48",
            "9.44",
            "96/96",
            "6/6",
        ):
            assert value in text
        assert "offline" in text.lower() and "synthetic" in text.lower()
        assert "Spider" in text and "leaderboard" in text
        js = client.get("/demo/assets/app.js").text
        for unsafe in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "eval(",
            "/v1/audit",
            "/v1/query",
            "document.write",
        ):
            assert unsafe not in js
        assert "textContent" in js


def test_metrics_source_and_dom_contract() -> None:
    import re

    summary = json.loads((ROOT / "docs/EVALUATION.json").read_text())
    html = (ROOT / "web/index.html").read_text()
    for data in summary["ablations"].values():
        assert f"{data['accuracy']['mean']:.2f}%" in html
        assert f"{data['latency']['total']['p50_ms'] / 1000:.2f}" in html
    for key in ("pruning_effect_percentage_points", "retry_uplift_percentage_points"):
        assert f"{summary[key]:.2f}" in html
    js = (ROOT / "web/app.js").read_text()
    ids = set(re.findall(r'id="([^"]+)"', html))
    references = set(re.findall(r'(?:byId|text)\("([^"]+)"', js))
    assert references <= ids
