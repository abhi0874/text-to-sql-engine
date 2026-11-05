"""Application-role pgvector ranking with strict catalog provenance checks."""

import json
import math
from typing import Any

import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector

from text2sql.catalog.descriptions import fixture_describer
from text2sql.catalog.embeddings import Embedder, make_embedder, validate_vectors
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Snapshot, canonical, objects
from text2sql.pruning.columns import select_columns
from text2sql.pruning.context import full_context, serialize
from text2sql.pruning.graph import expand
from text2sql.pruning.models import (
    PrunedSchema,
    PruningError,
    PruningSettings,
    ScoredColumn,
    ScoredTable,
    TableRef,
)


def validate_catalog(
    conn: psycopg.Connection[Any], snapshot: Snapshot, embedder: Embedder
) -> None:
    state = conn.execute("SELECT schema_fingerprint FROM catalog.state").fetchone()
    if state != (snapshot.fingerprint,):
        raise PruningError("Catalog metadata is stale or absent; refresh explicitly.")
    expected = objects(snapshot)
    provenance = canonical(
        {"embedding": embedder.provenance, "description": fixture_describer().revision}
    )
    rows = conn.execute(
        "SELECT identity,kind,fingerprint,provenance,dimension FROM catalog.entries"
    ).fetchall()
    if {r[0] for r in rows} != expected.keys() or any(
        r[1] != expected[r[0]].kind
        or r[2] != expected[r[0]].fingerprint
        or r[3] != provenance
        or r[4] != embedder.dimension
        for r in rows
    ):
        raise PruningError(
            "Catalog objects or embedding provenance do not match; refresh explicitly."
        )


def table_ranking(
    conn: psycopg.Connection[Any], vector: list[float], top_k: int
) -> tuple[ScoredTable, ...]:
    if not 1 <= top_k <= 50:
        raise PruningError("Table top-k is outside supported bounds.")
    rows = conn.execute(
        """SELECT identity, embedding <=> %s AS distance
        FROM catalog.entries WHERE kind='table'
        ORDER BY distance, identity COLLATE "C" LIMIT %s""",
        (Vector(vector), top_k),
    ).fetchall()
    result = []
    for identity, distance in rows:
        if distance is None or not math.isfinite(distance):
            raise PruningError("Cosine ranking produced an invalid distance.")
        schema, name = json.loads(identity)
        result.append(
            ScoredTable(
                table=TableRef(schema_name=schema, name=name),
                distance=distance,
                similarity=1 - distance,
            )
        )
    return tuple(result)


def column_ranking(
    conn: psycopg.Connection[Any],
    snapshot: Snapshot,
    vector: list[float],
    table_ids: tuple[str, ...],
    limit: int,
) -> tuple[ScoredColumn, ...]:
    allowed = [
        key
        for key, obj in objects(snapshot).items()
        if obj.kind == "column"
        and canonical([obj.table.schema_name, obj.table.name]) in table_ids
    ]
    rows = conn.execute(
        '''WITH scores AS (
        SELECT identity, embedding <=> %s AS distance,
        row_number() OVER (PARTITION BY identity::jsonb->>0, identity::jsonb->>1
            ORDER BY embedding <=> %s, identity COLLATE "C") AS rank
        FROM catalog.entries WHERE kind='column' AND identity=ANY(%s))
        SELECT identity,distance FROM scores WHERE rank<=%s
        ORDER BY distance,identity COLLATE "C"''',
        (Vector(vector), Vector(vector), allowed, limit),
    ).fetchall()
    result = []
    for identity, distance in rows:
        if distance is None or not math.isfinite(distance):
            raise PruningError("Column ranking produced an invalid distance.")
        schema, table, name = json.loads(identity)
        result.append(
            ScoredColumn(
                table=TableRef(schema_name=schema, name=table),
                name=name,
                distance=distance,
                similarity=1 - distance,
            )
        )
    return tuple(result)


def prune_connection(
    conn: psycopg.Connection[Any],
    question: str,
    settings: PruningSettings,
    embedder: Embedder,
) -> PrunedSchema:
    if not question.strip() or len(question) > 10000:
        raise PruningError("A question must contain 1–10000 characters.")
    conn.execute("SELECT pg_advisory_xact_lock_shared(1782341)")
    register_vector(conn)
    snapshot = introspect(conn, settings.catalog_schemas)
    validate_catalog(conn, snapshot, embedder)
    vector = validate_vectors(embedder.embed([question]), 1, embedder.dimension)[0]
    if not any(vector):
        raise PruningError("A zero question vector has undefined cosine similarity.")
    ranked = table_ranking(conn, vector, settings.table_top_k)
    return assemble(conn, snapshot, question, settings, vector, ranked)


def assemble(
    conn: psycopg.Connection[Any],
    snapshot: Snapshot,
    question: str,
    settings: PruningSettings,
    vector: list[float],
    ranked: tuple[ScoredTable, ...],
) -> PrunedSchema:
    expansion = expand(snapshot, tuple(c.table.identity for c in ranked), settings)
    scores = column_ranking(
        conn,
        snapshot,
        vector,
        expansion.table_ids,
        settings.max_columns_per_table
        + max(settings.column_candidates_per_table, settings.bridge_column_candidates),
    )
    tables = select_columns(snapshot, expansion, scores, settings)
    return PrunedSchema(
        question=question,
        schema_fingerprint=snapshot.fingerprint,
        candidates=ranked,
        expansion=expansion,
        tables=tables,
        context=serialize(tables, expansion.edges),
        full_context=full_context(snapshot),
        table_count=len(tables),
        column_count=sum(len(t.columns) for t in tables),
        mandatory_column_count=sum(
            bool(c.mandatory_reasons) for t in tables for c in t.columns
        ),
        table_budget=settings.max_expanded_tables,
        column_budget=settings.max_columns_per_table,
        optional_column_budget=settings.column_candidates_per_table,
    )


def prune(
    question: str, settings: PruningSettings, embedder: Embedder | None = None
) -> PrunedSchema:
    with psycopg.connect(settings.database_url.get_secret_value()) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        return prune_connection(
            conn, question, settings, embedder or make_embedder(settings)
        )
