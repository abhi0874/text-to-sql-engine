import psycopg
import pytest

from text2sql.seed.load import SetupSettings

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM catalog.entries",
        "SELECT * FROM catalog.state",
        "DELETE FROM catalog.entries",
        "UPDATE catalog.entries SET description='forbidden'",
        "INSERT INTO catalog.state (schema_fingerprint) VALUES ('forbidden')",
        "CREATE TABLE catalog.forbidden (id integer)",
        "ALTER TABLE catalog.entries ADD COLUMN forbidden integer",
        "DROP TABLE catalog.entries",
    ],
)
def test_query_role_cannot_access_catalog(statement: str) -> None:
    with psycopg.connect(
        SetupSettings().query_database_url.get_secret_value(), autocommit=True
    ) as conn:
        conn.execute("SET default_transaction_read_only=off")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TABLE catalog.forbidden (id integer)",
        "ALTER TABLE catalog.entries ADD COLUMN forbidden integer",
        "DROP TABLE catalog.entries",
        "TRUNCATE catalog.entries",
        "CREATE TABLE public.forbidden (id integer)",
    ],
)
def test_app_catalog_dml_does_not_allow_ddl(statement: str) -> None:
    with psycopg.connect(
        SetupSettings().database_url.get_secret_value(), autocommit=True
    ) as conn:
        assert (
            conn.execute("SELECT count(*) FROM catalog.entries").fetchone() is not None
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)
