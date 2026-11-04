import io
import json
from unittest.mock import AsyncMock

import psycopg
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from text2sql.api.app import create_app
from text2sql.config import Settings
from text2sql.errors import DatabaseUnavailable
from text2sql.logging import configure_logging


def test_error_contract() -> None:
    error = DatabaseUnavailable()
    assert error.status_code == 503
    assert error.as_dict() == {
        "code": "database_unavailable",
        "message": "Database is unavailable.",
    }


def test_database_failure_is_safe(monkeypatch: pytest.MonkeyPatch) -> None:
    # Substitution is confined to the failure-serialization unit test.
    connect = AsyncMock(
        side_effect=psycopg.OperationalError(
            "password=private-password /internal/source.py connection failed"
        )
    )
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", connect)
    settings = Settings(
        database_url=SecretStr("postgresql://unit:private-password@localhost/unit")
    )
    stream = io.StringIO()
    with TestClient(create_app(settings)) as client:
        configure_logging("INFO", stream)
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == DatabaseUnavailable().as_dict()
    connect.assert_awaited_once()
    combined = response.text + stream.getvalue()
    assert "private-password" not in combined
    assert "/internal" not in combined
    assert "OperationalError" not in combined
    assert json.loads(stream.getvalue())["level"] == "WARNING"


def test_startup_validates_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    with pytest.raises(ValidationError, match="database_url"):
        with TestClient(create_app()):
            pytest.fail("Invalid configuration allowed startup")
