import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from text2sql.seed.load import APP_ROLE, QUERY_ROLE, SetupSettings

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO business.regions VALUES (99999, 'forbidden')",
        "UPDATE business.regions SET name='forbidden' WHERE id=1",
        "DELETE FROM business.regions WHERE id=1",
        "TRUNCATE business.regions CASCADE",
        "CREATE TABLE business.forbidden (id int)",
        "ALTER TABLE business.regions ADD COLUMN forbidden int",
        "DROP TABLE business.regions CASCADE",
        "CREATE TABLE public.forbidden (id int)",
        "CREATE TEMP TABLE forbidden (id int)",
        "CREATE SCHEMA forbidden",
        "SET ROLE text2sql_local",
    ],
)
def test_raw_mutation_denied_even_with_readonly_off(statement: str) -> None:
    with psycopg.connect(
        SetupSettings().query_database_url.get_secret_value(), autocommit=True
    ) as conn:
        assert conn.execute("SHOW default_transaction_read_only").fetchone() == ("on",)
        conn.execute("SET default_transaction_read_only=off")
        assert conn.execute("SHOW transaction_read_only").fetchone() == ("off",)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


@pytest.mark.parametrize("role", [APP_ROLE, QUERY_ROLE])
def test_role_attributes_and_boundaries(role: str) -> None:
    settings = SetupSettings()
    url = settings.database_url if role == APP_ROLE else settings.query_database_url
    with psycopg.connect(url.get_secret_value(), autocommit=True) as conn:
        assert conn.execute("SELECT current_user").fetchone() == (role,)
        attrs = conn.execute(
            "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, "
            "rolbypassrls, rolreplication, rolinherit FROM pg_roles WHERE "
            "rolname=current_user"
        ).fetchone()
        assert attrs == (True, False, False, False, False, False, False)
        assert conn.execute(
            "SELECT count(*) FROM pg_auth_members WHERE member=(SELECT oid "
            "FROM pg_roles WHERE rolname=current_user)"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM pg_class WHERE "
            "relnamespace='business'::regnamespace AND relowner=(SELECT oid "
            "FROM pg_roles WHERE rolname=current_user)"
        ).fetchone() == (0,)
        if role == QUERY_ROLE:
            count = conn.execute("SELECT count(*) FROM business.orders").fetchone()
            assert count and count[0] > 0
        else:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("SELECT * FROM business.orders")
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(make_conninfo(url.get_secret_value(), dbname="postgres"))
