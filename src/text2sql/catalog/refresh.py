"""Atomic fingerprint-driven catalog refresh with no retrieval feature."""

import json
from typing import Any

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector

from text2sql.catalog.descriptions import Describer, fixture_describer
from text2sql.catalog.embeddings import (
    CatalogSettings,
    Embedder,
    make_embedder,
    validate_vectors,
)
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Frozen, canonical, diff, digest, objects


class RefreshSummary(Frozen):
    schema_fingerprint: str
    added: int
    changed: int
    removed: int
    unchanged: int
    descriptions: int
    embeddings: int
    total: int


def refresh_connection(
    conn: psycopg.Connection[Any],
    settings: CatalogSettings,
    describer: Describer,
    embedder: Embedder,
) -> RefreshSummary:
    """Caller owns transaction; never commit within this function."""
    conn.execute("SELECT pg_advisory_xact_lock(1782341)")
    register_vector(conn)
    snapshot = introspect(conn, settings.catalog_schemas)
    current = objects(snapshot)
    provenance = canonical(
        {"embedding": embedder.provenance, "description": describer.revision}
    )
    previous = {
        r[0]: r[1:]
        for r in conn.execute(
            "SELECT identity, fingerprint, provenance, description FROM catalog.entries"
        )
    }
    stored = {key: digest(row[0] + row[1]) for key, row in previous.items()}
    desired = {
        key: digest(obj.fingerprint + provenance) for key, obj in current.items()
    }
    plan = diff(stored, desired)
    changed = sorted(plan.added + plan.changed)
    descriptions = []
    description_count = 0
    for key in changed:
        old = previous.get(key)
        if (
            old is None
            or old[0] != current[key].fingerprint
            or (json.loads(old[1])["description"] != describer.revision)
        ):
            descriptions.append(describer.describe(current[key]))
            description_count += 1
        else:
            descriptions.append(old[2])
    vectors = (
        validate_vectors(embedder.embed(descriptions), len(changed), embedder.dimension)
        if changed
        else []
    )
    for key, description, vector in zip(changed, descriptions, vectors, strict=True):
        obj = current[key]
        conn.execute(
            """INSERT INTO catalog.entries
            (identity,kind,fingerprint,description,provenance,dimension,embedding)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (identity) DO UPDATE SET kind=excluded.kind,
              fingerprint=excluded.fingerprint, description=excluded.description,
              provenance=excluded.provenance, dimension=excluded.dimension,
              embedding=excluded.embedding, refreshed_at=transaction_timestamp()
        """,
            (
                key,
                obj.kind,
                obj.fingerprint,
                description,
                provenance,
                embedder.dimension,
                Vector(vector),
            ),
        )
    if plan.removed:
        conn.execute(
            "DELETE FROM catalog.entries WHERE identity=ANY(%s)", (list(plan.removed),)
        )
    conn.execute(
        """INSERT INTO catalog.state (singleton,schema_fingerprint) VALUES (true,%s)
        ON CONFLICT (singleton) DO UPDATE SET
        schema_fingerprint=excluded.schema_fingerprint,
        refreshed_at=transaction_timestamp()""",
        (snapshot.fingerprint,),
    )
    return RefreshSummary(
        schema_fingerprint=snapshot.fingerprint,
        added=len(plan.added),
        changed=len(plan.changed),
        removed=len(plan.removed),
        unchanged=len(plan.unchanged),
        descriptions=description_count,
        embeddings=len(changed),
        total=len(current),
    )


def refresh(
    settings: CatalogSettings,
    describer: Describer | None = None,
    embedder: Embedder | None = None,
) -> RefreshSummary:
    with psycopg.connect(settings.database_url.get_secret_value()) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        return refresh_connection(
            conn,
            settings,
            describer or fixture_describer(),
            embedder or make_embedder(settings),
        )


def main() -> None:
    try:
        print(refresh(CatalogSettings()).model_dump_json())
    except Exception:
        raise SystemExit(
            "Catalog refresh failed; committed catalog state was not advanced."
        ) from None


if __name__ == "__main__":
    main()
