"""Requires the real local database; no fallback, mocks, or automatic skips."""

import psycopg
import pytest
from fastapi.testclient import TestClient

from text2sql.api.app import create_app
from text2sql.config import Settings

pytestmark = pytest.mark.integration


def test_health_checks_real_postgresql_and_vector() -> None:
    settings = Settings()
    # The route uses the production check_database implementation and SELECT 1.
    with TestClient(create_app(settings)) as client:
        response = client.get("/health")
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "healthy"}
    with psycopg.connect(
        settings.database_url.get_secret_value(),
        connect_timeout=3,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT extname, extversion FROM pg_extension WHERE extname = %s",
                ("vector",),
            )
            row = cursor.fetchone()
    assert row is not None, "Install the vector extension in the configured database"
    assert row[0] == "vector"
    assert isinstance(row[1], str) and row[1]
