from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from pgvector.psycopg import register_vector

from text2sql.catalog.descriptions import (
    CatalogError,
    Describer,
    FixtureClient,
    fixture_describer,
)
from text2sql.catalog.embeddings import CatalogSettings, FakeEmbedder
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import canonical, diff, objects
from text2sql.catalog.refresh import refresh, refresh_connection
from text2sql.seed.load import SetupSettings, reset

pytestmark = pytest.mark.integration


@pytest.fixture
def db() -> Iterator[psycopg.Connection[Any]]:
    settings = SetupSettings()
    reset(settings)
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        yield conn
        conn.rollback()


def test_catalog_introspection_fixture_coverage(db: psycopg.Connection[Any]) -> None:
    snapshot = introspect(db)
    assert len(snapshot.tables) == 67
    assert {t.schema_name for t in snapshot.tables} == {"business"}
    by_name = {t.name: t for t in snapshot.tables}
    assert by_name["orders"].primary_key is not None
    assert by_name["orders"].primary_key.columns == ("id",)
    fk = next(
        f for f in by_name["orders"].foreign_keys if f.columns == ("customer_id",)
    )
    assert (fk.target_schema, fk.target_table, fk.target_columns) == (
        "business",
        "customers",
        ("id",),
    )
    assert by_name["employee_skills"].primary_key is not None
    assert by_name["employee_skills"].primary_key.columns == ("employee_id", "skill_id")
    assert (
        by_name["orders"].comment
        and "Synthetic enterprise" in by_name["orders"].comment
    )
    client = FixtureClient()
    assert set(client.fixtures) == {
        f"{t.schema_name}.{t.name}" for t in snapshot.tables
    }
    describer = fixture_describer()
    all_objects = objects(snapshot)
    assert all(describer.describe(obj).strip() for obj in all_objects.values())
    assert describer.calls == len(all_objects)
    with pytest.raises(ValueError):
        introspect(db, ("pg_catalog",))
    db.execute("CREATE VIEW business.excluded_view AS SELECT 1 AS id")
    assert len(introspect(db).tables) == 67


def test_catalog_first_unchanged_and_vector_roundtrip(
    db: psycopg.Connection[Any],
) -> None:
    # Use normal application credentials for actual refresh, not the bootstrap role.
    describer = fixture_describer()
    embedder = FakeEmbedder()
    settings = CatalogSettings()
    first = refresh(settings, describer, embedder)
    assert first.added == first.total > 67
    assert first.embeddings == first.descriptions == first.total
    assert first.changed == first.removed == 0
    calls = (describer.calls, embedder.calls)
    second = refresh(settings, describer, embedder)
    assert second.schema_fingerprint == first.schema_fingerprint
    assert (
        second.added
        == second.changed
        == second.removed
        == second.embeddings
        == second.descriptions
        == 0
    )
    assert (describer.calls, embedder.calls) == calls
    register_vector(db)
    row = db.execute(
        "SELECT description,embedding,dimension "
        "FROM catalog.entries ORDER BY identity LIMIT 1"
    ).fetchone()
    assert row is not None
    expected = embedder.embed([row[0]])[0]
    assert row[1].to_list() == pytest.approx(expected, abs=1e-7)
    assert row[2] == embedder.dimension
    assert db.execute(
        "SELECT max(embedding <-> embedding) FROM catalog.entries"
    ).fetchone() == (0.0,)
    assert db.execute("SELECT schema_fingerprint FROM catalog.state").fetchone() == (
        first.schema_fingerprint,
    )
    # A changed provider dimension refreshes every vector, never mixes stale ones.
    changed = refresh(settings, embedder=FakeEmbedder(7))
    assert changed.changed == first.total
    assert db.execute(
        "SELECT DISTINCT public.vector_dims(embedding) FROM catalog.entries"
    ).fetchall() == [(7,)]
    with pytest.raises(psycopg.errors.CheckViolation), db.transaction():
        db.execute("UPDATE catalog.entries SET dimension=99")


def test_catalog_comment_drift_incremental_and_removed(
    db: psycopg.Connection[Any],
) -> None:
    settings = CatalogSettings()
    describer = fixture_describer()
    embedder = FakeEmbedder()
    initial = refresh_connection(db, settings, describer, embedder)
    db.execute("COMMENT ON COLUMN business.orders.status IS 'Order lifecycle state.'")
    current = introspect(db)
    column = next(
        c
        for t in current.tables
        if t.name == "orders"
        for c in t.columns
        if c.name == "status"
    )
    assert column.comment == "Order lifecycle state."
    changed = refresh_connection(db, settings, describer, embedder)
    assert changed.changed == changed.embeddings == changed.descriptions == 2
    assert changed.schema_fingerprint != initial.schema_fingerprint
    assert changed.unchanged == initial.total - 2
    db.execute("ALTER TABLE business.orders ADD COLUMN catalog_probe integer DEFAULT 1")
    added = refresh_connection(db, settings, describer, embedder)
    assert (added.added, added.changed) == (1, 1)
    db.execute("ALTER TABLE business.orders DROP COLUMN catalog_probe")
    removed = refresh_connection(db, settings, describer, embedder)
    assert (removed.removed, removed.changed) == (1, 1)
    assert db.execute(
        "SELECT count(*) FROM catalog.entries WHERE identity=%s",
        (canonical(["business", "orders", "catalog_probe"]),),
    ).fetchone() == (0,)


@pytest.mark.parametrize(
    "ddl",
    [
        "ALTER TABLE business.regions ALTER COLUMN name TYPE varchar(200)",
        "ALTER TABLE business.regions ALTER COLUMN name DROP NOT NULL",
        "COMMENT ON TABLE business.regions IS 'Changed fixture comment'",
        "ALTER TABLE business.employee_skills DROP CONSTRAINT employee_skills_pkey",
        "ALTER TABLE business.orders DROP CONSTRAINT orders_customer_id_fkey",
    ],
)
def test_catalog_real_ddl_drift(db: psycopg.Connection[Any], ddl: str) -> None:
    before = introspect(db)
    db.execute(ddl)
    after = introspect(db)
    plan = diff(
        {k: o.fingerprint for k, o in objects(before).items()},
        {k: o.fingerprint for k, o in objects(after).items()},
    )
    assert plan.changed
    assert before.fingerprint != after.fingerprint


def test_catalog_new_removed_table_and_composite_fk(
    db: psycopg.Connection[Any],
) -> None:
    settings = CatalogSettings()
    fixture = FixtureClient()
    fixture.fixtures["business.catalog_probe"] = (
        "Probe referencing an employee skill pair."
    )
    describer = Describer(fixture, "probe-fixtures")
    embedder = FakeEmbedder()
    refresh_connection(db, settings, describer, embedder)
    db.execute("""CREATE TABLE business.catalog_probe (
        employee integer, skill integer,
        PRIMARY KEY (skill,employee),
        FOREIGN KEY (employee,skill)
        REFERENCES business.employee_skills(employee_id,skill_id))""")
    snapshot = introspect(db)
    probe = next(t for t in snapshot.tables if t.name == "catalog_probe")
    assert probe.primary_key and probe.primary_key.columns == ("skill", "employee")
    assert probe.foreign_keys[0].columns == ("employee", "skill")
    assert probe.foreign_keys[0].target_columns == ("employee_id", "skill_id")
    added = refresh_connection(db, settings, describer, embedder)
    assert (added.added, added.changed) == (3, 0)
    db.execute("DROP TABLE business.catalog_probe")
    removed = refresh_connection(db, settings, describer, embedder)
    assert (removed.removed, removed.changed) == (3, 0)


@pytest.mark.parametrize(
    "failure", ["description", "dimension", "embedding", "storage"]
)
def test_catalog_failure_rolls_back(db: psycopg.Connection[Any], failure: str) -> None:
    settings = CatalogSettings()
    refresh_connection(db, settings, fixture_describer(), FakeEmbedder())
    baseline = db.execute(
        "SELECT identity,fingerprint,embedding::text "
        "FROM catalog.entries ORDER BY identity"
    ).fetchall()
    state = db.execute("SELECT * FROM catalog.state").fetchall()
    with pytest.raises((CatalogError, psycopg.Error)), db.transaction():
        db.execute("COMMENT ON TABLE business.orders IS 'Drift triggers refresh'")
        describer = fixture_describer()
        embedder = FakeEmbedder()
        if failure == "description":
            describer = Describer(FixtureClient({}), "missing")
        elif failure == "dimension":

            class WrongDimension(FakeEmbedder):
                def embed(self, texts: list[str]) -> list[list[float]]:
                    return [[0.0] for _ in texts]

            embedder = WrongDimension()
        elif failure == "embedding":

            class FailingEmbedder(FakeEmbedder):
                def embed(self, texts: list[str]) -> list[list[float]]:
                    raise CatalogError("Injected embedding failure.")

            embedder = FailingEmbedder()
        else:
            # Fail the final state write, after entry updates have occurred.
            db.execute(
                "ALTER TABLE catalog.state ADD CHECK (schema_fingerprint='impossible') "
                "NOT VALID"
            )
        refresh_connection(db, settings, describer, embedder)
    assert (
        db.execute(
            "SELECT identity,fingerprint,embedding::text "
            "FROM catalog.entries ORDER BY identity"
        ).fetchall()
        == baseline
    )
    assert db.execute("SELECT * FROM catalog.state").fetchall() == state


def test_catalog_reset_lifecycle(db: psycopg.Connection[Any]) -> None:
    refresh(CatalogSettings())
    # No open transaction on db before reset takes exclusive schema locks.
    reset(SetupSettings())
    assert db.execute("SELECT count(*) FROM catalog.entries").fetchone() == (0,)
    assert db.execute("SELECT count(*) FROM catalog.state").fetchone() == (0,)
    assert len(introspect(db).tables) == 67


def test_catalog_missing_schema_does_not_publish_empty_state(
    db: psycopg.Connection[Any],
) -> None:
    first = refresh_connection(
        db, CatalogSettings(), fixture_describer(), FakeEmbedder()
    )
    with pytest.raises(ValueError, match="missing"), db.transaction():
        refresh_connection(
            db,
            CatalogSettings(catalog_schemas=("absent_schema",)),
            fixture_describer(),
            FakeEmbedder(),
        )
    assert db.execute("SELECT schema_fingerprint FROM catalog.state").fetchone() == (
        first.schema_fingerprint,
    )
