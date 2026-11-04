import psycopg
import pytest
from psycopg import sql

from text2sql.seed.dataset import fingerprint, generate, tables
from text2sql.seed.load import SetupSettings, reset

pytestmark = pytest.mark.integration


def test_schema_data_and_repeatable_reset() -> None:
    settings = SetupSettings()
    first = reset(settings)
    second = reset(settings)
    assert first == second
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        names = {
            r[0]
            for r in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='business' AND "
                "table_type='BASE TABLE'"
            )
        }
        assert len(names) >= 60
        assert {
            "customers",
            "orders",
            "inventory",
            "employees",
            "invoices",
            "tickets",
        } <= names
        dataset = {}
        for table in tables():
            rows = conn.execute(
                sql.SQL("SELECT * FROM business.{} ORDER BY id").format(
                    sql.Identifier(table.name)
                )
            ).fetchall()
            assert rows
            dataset[table.name] = rows
        assert fingerprint(dataset) == fingerprint(
            generate(settings.data_seed, settings.data_scale)
        )
        assert conn.execute(
            "SELECT count(*) FROM pg_constraint WHERE "
            "connamespace='business'::regnamespace AND contype='p'"
        ).fetchone() == (len(names),)
        invalid = conn.execute(
            "SELECT count(*) FROM pg_constraint WHERE "
            "connamespace='business'::regnamespace AND NOT "
            "convalidated"
        ).fetchone()
        assert invalid == (0,)
        # The engine validates every loaded FK; additionally reject an orphan.
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute("UPDATE business.orders SET customer_id=-1 WHERE id=1")
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute(
                "INSERT INTO business.regions SELECT * FROM business.regions LIMIT 1"
            )
        with pytest.raises(psycopg.errors.CheckViolation), conn.transaction():
            conn.execute("UPDATE business.order_items SET quantity=-1 WHERE id=1")
        with pytest.raises(psycopg.errors.UniqueViolation), conn.transaction():
            conn.execute(
                "UPDATE business.regions SET name=(SELECT name "
                "FROM business.regions WHERE id=1) WHERE id=2"
            )


def test_future_table_acl() -> None:
    settings = SetupSettings()
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("CREATE TABLE business.acl_probe (id integer)")
        row = conn.execute(
            "SELECT "
            "has_table_privilege('text2sql_query','business.acl_probe','SELECT'), "
            "has_table_privilege('text2sql_query','business.acl_probe','INSERT')"
        ).fetchone()
        assert row == (True, False)
        conn.rollback()


def test_failed_load_rolls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    from text2sql.seed import load

    settings = SetupSettings()
    original = generate(settings.data_seed, settings.data_scale)
    broken = generate(settings.data_seed, settings.data_scale)
    broken["satisfaction_surveys"][0] = (1, -1, 3, "2024-01-01")
    monkeypatch.setattr(load, "generate", lambda seed, scale: broken)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        reset(settings)
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        actual = {
            table.name: conn.execute(
                sql.SQL("SELECT * FROM business.{} ORDER BY id").format(
                    sql.Identifier(table.name)
                )
            ).fetchall()
            for table in tables()
        }
    assert fingerprint(actual) == fingerprint(original)
