from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from pgvector.psycopg import register_vector

from text2sql.catalog.descriptions import fixture_describer
from text2sql.catalog.embeddings import CatalogSettings, FakeEmbedder
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import canonical
from text2sql.catalog.refresh import refresh
from text2sql.pruning.models import PruningError, PruningSettings
from text2sql.pruning.retrieval import (
    column_ranking,
    prune,
    prune_connection,
    table_ranking,
    validate_catalog,
)
from text2sql.seed.load import SetupSettings, reset

pytestmark = pytest.mark.integration


@pytest.fixture
def db() -> Iterator[psycopg.Connection[Any]]:
    reset(SetupSettings())
    refresh(CatalogSettings(), embedder=FakeEmbedder(2))
    with psycopg.connect(
        SetupSettings().bootstrap_database_url.get_secret_value()
    ) as conn:
        register_vector(conn)
        yield conn
        conn.rollback()


class FixedQuestion(FakeEmbedder):
    def __init__(self) -> None:
        super().__init__(2)

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += len(texts)
        return [[1.0, 0.0] for _ in texts]


def test_pgvector_top_k_ties_and_column_scope(db: psycopg.Connection[Any]) -> None:
    db.execute("UPDATE catalog.entries SET embedding='[1,0]'::public.vector")
    top = table_ranking(db, [1.0, 0.0], 5)
    expected = db.execute(
        "SELECT identity FROM catalog.entries WHERE kind='table' "
        'ORDER BY identity COLLATE "C" LIMIT 5'
    ).fetchall()
    assert [c.table.identity for c in top] == [r[0] for r in expected]
    assert all(c.distance == 0 and c.similarity == 1 for c in top)
    assert top == table_ranking(db, [1.0, 0.0], 5)
    columns = column_ranking(
        db, introspect(db), [1.0, 0.0], (canonical(["business", "orders"]),), 2
    )
    assert len(columns) == 2
    assert all(c.table.name == "orders" for c in columns)
    with pytest.raises(PruningError):
        table_ranking(db, [1.0, 0.0], 0)


def test_real_graph_bridges_keys_and_one_question_embedding(
    db: psycopg.Connection[Any],
) -> None:
    db.execute("UPDATE catalog.entries SET embedding='[0,1]'::public.vector")
    db.execute(
        "UPDATE catalog.entries SET embedding='[1,0]'::public.vector WHERE identity=%s",
        (canonical(["business", "customers"]),),
    )
    db.execute(
        "UPDATE catalog.entries SET embedding='[0.9,0.1]'::public.vector "
        "WHERE identity=%s",
        (canonical(["business", "products"]),),
    )
    provider = FixedQuestion()
    settings = PruningSettings(table_top_k=2, embedding_dimension=2)
    result = prune_connection(db, "Customer product quantities", settings, provider)
    assert provider.calls == 1
    assert [c.table.name for c in result.candidates] == ["customers", "products"]
    assert len(result.expansion.components) == 1
    assert result.expansion.bridge_ids
    by_id = {t.table.identity: t for t in result.tables}
    for edge in result.expansion.edges:
        source = by_id[canonical([edge.source_schema, edge.source_table])]
        target = by_id[canonical([edge.target_schema, edge.target_table])]
        assert set(edge.columns) <= {c.metadata.name for c in source.columns}
        assert set(edge.target_columns) <= {c.metadata.name for c in target.columns}
    assert result == prune_connection(
        db, "Customer product quantities", settings, FixedQuestion()
    )
    assert all(len(t.columns) <= settings.max_columns_per_table for t in result.tables)
    assert all(
        c.mandatory_reasons
        for t in result.tables
        if t.reason == "bridge"
        for c in t.columns
    )


def test_provenance_and_stale_catalog_rejected(db: psycopg.Connection[Any]) -> None:
    snapshot = introspect(db)
    with pytest.raises(PruningError, match="provenance"):
        validate_catalog(db, snapshot, FakeEmbedder(16))
    db.execute("UPDATE catalog.state SET schema_fingerprint='stale'")
    with pytest.raises(PruningError, match="stale"):
        prune_connection(
            db, "test", PruningSettings(embedding_dimension=2), FixedQuestion()
        )


def test_normal_application_pruning_and_provider_refresh_reuse(
    db: psycopg.Connection[Any],
) -> None:
    describer = fixture_describer()
    refreshed = refresh(CatalogSettings(), describer, FakeEmbedder(16))
    assert refreshed.embeddings == 322 and refreshed.descriptions == 0
    assert describer.calls == 0
    settings = PruningSettings()
    first = prune("customer invoices", settings, FakeEmbedder())
    second = prune("customer invoices", settings, FakeEmbedder())
    assert first == second
    assert first.table_count <= settings.max_expanded_tables
    assert first.column_count <= first.table_count * settings.max_columns_per_table
    with pytest.raises(PruningError):
        prune("", settings)


def test_zero_and_incomplete_catalog_fail_closed(db: psycopg.Connection[Any]) -> None:
    class Zero(FixedQuestion):
        def embed(self, texts: list[str]) -> list[list[float]]:
            return [[0.0, 0.0] for _ in texts]

    with pytest.raises(PruningError, match="zero"):
        prune_connection(db, "question", PruningSettings(embedding_dimension=2), Zero())
    db.execute(
        "DELETE FROM catalog.entries WHERE identity=%s",
        (canonical(["business", "orders"]),),
    )
    with pytest.raises(PruningError, match="objects"):
        validate_catalog(db, introspect(db), FixedQuestion())


def test_algorithm_evaluation_uses_one_vector_per_question(
    db: psycopg.Connection[Any],
) -> None:
    from text2sql.pruning.evaluation import EvaluationSettings, evaluate_items
    from text2sql.pruning.metrics import Benchmark, BenchmarkItem, aggregate

    item = BenchmarkItem(
        id="unit-1",
        domain="fixture",
        category="single",
        question="customer orders",
        gold_tables=("business.orders",),
    )
    benchmark = Benchmark(
        version="test-only",
        construction="Injected algorithm test, not semantic quality",
        items=(item,),
    )
    settings = EvaluationSettings(
        embedding_dimension=2,
        evaluation_tokenizer="unit-tokenizer",
        evaluation_tokenizer_revision="fixture-v1",
    )
    embedder = FixedQuestion()
    # This injected byte counter exercises plumbing only; not a published token metric.
    results = evaluate_items(
        db,
        introspect(db),
        benchmark,
        settings,
        embedder,
        lambda text: len(text.encode()),
    )
    assert embedder.calls == 1 and len(results) == 1
    assert aggregate(results).recall_at_k == results[0].recall_at_k
    with pytest.raises(PruningError, match="unique"):
        evaluate_items(
            db,
            introspect(db),
            benchmark.model_copy(update={"items": (item, item)}),
            settings,
            embedder,
            len,
        )
    invalid = benchmark.model_copy(
        update={
            "items": (item.model_copy(update={"gold_tables": ("business.absent",)}),)
        }
    )
    with pytest.raises(PruningError, match="absent"):
        evaluate_items(db, introspect(db), invalid, settings, embedder, len)
    with pytest.raises(PruningError, match="k values"):
        evaluate_items(
            db,
            introspect(db),
            benchmark,
            settings.model_copy(update={"recall_k": ()}),
            embedder,
            len,
        )
