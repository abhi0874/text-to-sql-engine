import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from text2sql.catalog.models import (
    Column,
    ForeignKey,
    PrimaryKey,
    Snapshot,
    Table,
    canonical,
)
from text2sql.pruning.columns import select_columns
from text2sql.pruning.context import full_context, serialize
from text2sql.pruning.graph import expand, graph, shortest_path
from text2sql.pruning.metrics import (
    Benchmark,
    QuestionMetrics,
    aggregate,
    macro_mean,
    recall_at_k,
    token_reduction,
)
from text2sql.pruning.models import (
    PruningError,
    PruningSettings,
    ScoredColumn,
    TableRef,
)


def key(name: str) -> str:
    return canonical(["business", name])


def snapshot() -> Snapshot:
    def table(
        name: str, names: tuple[str, ...], fks: tuple[ForeignKey, ...] = ()
    ) -> Table:
        return Table(
            schema_name="business",
            name=name,
            columns=tuple(
                Column(name=c, type="integer", nullable=False, position=i + 1)
                for i, c in enumerate(names)
            ),
            primary_key=PrimaryKey(name=name + "_pk", columns=("id",)),
            foreign_keys=fks,
        )

    def fk(target: str) -> ForeignKey:
        return ForeignKey(
            name="bridge_" + target,
            source_schema="business",
            source_table="bridge",
            columns=(target + "_id",),
            target_schema="business",
            target_table=target,
            target_columns=("id",),
        )

    return Snapshot(
        database="fixture",
        tables=(
            table("a", ("id", "amount")),
            table("b", ("id", "value")),
            table("bridge", ("id", "a_id", "b_id", "note"), (fk("a"), fk("b"))),
            table("isolated", ("id",)),
        ),
    )


def test_expansion_bridge_bounds_and_disconnected() -> None:
    s = snapshot()
    settings = PruningSettings(table_top_k=2, max_join_hops=2, max_expanded_tables=3)
    expanded = expand(s, (key("a"), key("b")), settings)
    assert expanded.bridge_ids == (key("bridge"),)
    assert len(expanded.edges) == 2
    assert len(expanded.components) == 1
    assert expanded == expand(s, (key("a"), key("b")), settings)
    blocked = expand(
        s, (key("a"), key("b")), settings.model_copy(update={"max_expanded_tables": 2})
    )
    assert not blocked.bridge_ids and len(blocked.components) == 2
    assert blocked.unconnected_semantic_ids == (key("b"),)
    hops = expand(
        s, (key("a"), key("b")), settings.model_copy(update={"max_join_hops": 1})
    )
    assert len(hops.components) == 2
    isolated = expand(s, (key("a"), key("isolated")), settings)
    assert len(isolated.components) == 2 and not isolated.edges
    same = shortest_path(graph(s), key("a"), {key("a")}, 0)
    assert same is not None and same.tables == (key("a"),)
    with pytest.raises(PruningError):
        expand(s, (), settings)
    with pytest.raises(PruningError):
        expand(s, (key("a"), key("a")), settings)
    with pytest.raises(PruningError):
        expand(s, (key("absent"),), settings)
    with pytest.raises(PruningError):
        expand(
            s,
            (key("a"), key("b"), key("bridge")),
            settings.model_copy(update={"max_expanded_tables": 2}),
        )


def test_equal_paths_and_composite_direction_are_stable() -> None:
    s = snapshot()
    bridge = next(t for t in s.tables if t.name == "bridge")
    alternative = bridge.model_copy(
        update={
            "name": "z_bridge",
            "foreign_keys": tuple(
                f.model_copy(update={"source_table": "z_bridge", "name": "z_" + f.name})
                for f in bridge.foreign_keys
            ),
        }
    )
    s = s.model_copy(update={"tables": (*s.tables, alternative)})
    settings = PruningSettings(table_top_k=2, max_join_hops=2)
    result = expand(s, (key("b"), key("a")), settings)
    assert result.bridge_ids == (key("bridge"),)
    assert result == expand(
        s.model_copy(update={"tables": tuple(reversed(s.tables))}),
        (key("b"), key("a")),
        settings,
    )
    fk = bridge.foreign_keys[0].model_copy(
        update={"columns": ("a_id", "note"), "target_columns": ("id", "amount")}
    )
    modified = bridge.model_copy(update={"foreign_keys": (fk, bridge.foreign_keys[1])})
    composite = s.model_copy(
        update={
            "tables": tuple(modified if t.name == "bridge" else t for t in s.tables)
        }
    )
    result = expand(composite, (key("a"), key("b")), settings)
    chosen = next(e for e in result.edges if e.target_table == "a")
    assert chosen.columns == ("a_id", "note") and chosen.target_columns == (
        "id",
        "amount",
    )
    # Direction is retained even when BFS traverses reference -> source.
    assert chosen.source_table == "bridge"


def test_columns_preserve_keys_and_semantic_budget() -> None:
    s = snapshot()
    settings = PruningSettings(table_top_k=2, column_candidates_per_table=1)
    expansion = expand(s, (key("a"), key("b")), settings)
    scores = tuple(
        ScoredColumn(
            table=TableRef(schema_name="business", name=t),
            name=c,
            distance=d,
            similarity=1 - d,
        )
        for t, c, d in [
            ("a", "id", 0.0),
            ("a", "amount", 0.1),
            ("b", "value", 0.2),
            ("bridge", "note", 0.0),
            ("isolated", "id", 0.0),
        ]
    )
    selected = select_columns(s, expansion, scores, settings)
    by_name = {t.table.name: t for t in selected}
    assert [c.metadata.name for c in by_name["a"].columns] == ["id", "amount"]
    assert [c.metadata.name for c in by_name["bridge"].columns] == [
        "id",
        "a_id",
        "b_id",
    ]
    assert all(c.mandatory_reasons for c in by_name["bridge"].columns)
    assert "isolated" not in by_name
    with pytest.raises(PruningError, match="Mandatory"):
        select_columns(
            s,
            expansion,
            scores,
            settings.model_copy(update={"max_columns_per_table": 2}),
        )
    bad = ScoredColumn(
        table=TableRef(schema_name="business", name="a"),
        name="absent",
        distance=0,
        similarity=1,
    )
    with pytest.raises(PruningError, match="unknown"):
        select_columns(s, expansion, (bad,), settings)
    bridge_extra = select_columns(
        s,
        expansion,
        scores,
        settings.model_copy(update={"bridge_column_candidates": 1}),
    )
    assert len(next(t for t in bridge_extra if t.reason == "bridge").columns) == 4
    text = serialize(selected, expansion.edges)
    assert text == serialize(
        tuple(reversed(selected)), tuple(reversed(expansion.edges))
    )
    assert 'FK "business"."bridge"("a_id") -> "business"."a"("id")' in text
    assert len(text) < len(full_context(s))
    assert "SELECT" not in text


def example_result(
    ident: str,
    gold: tuple[str, ...],
    ranking: tuple[str, ...],
    final: tuple[str, ...],
    full: int,
    pruned: int,
) -> QuestionMetrics:
    return QuestionMetrics(
        id=ident,
        question="unit fixture",
        gold_tables=gold,
        ranking=(),
        recall_at_k={
            1: recall_at_k(gold, ranking, 1),
            2: recall_at_k(gold, ranking, 2),
        },
        expanded_gold_coverage=recall_at_k(gold, final, len(final)),
        final_tables=final,
        bridge_tables=tuple(t for t in final if t not in ranking),
        disconnected_components=(final,),
        selected_columns={},
        context="unit fixture",
        tokens=token_reduction(full, pruned),
    )


def test_metric_math_hand_calculated() -> None:
    assert recall_at_k(("a", "b"), ("a", "x", "b"), 1) == 0.5
    assert recall_at_k(("a", "b"), ("a", "x", "b"), 3) == 1
    assert recall_at_k(("a", "a", "b"), ("a", "a"), 2) == 0.5
    assert macro_mean([0.5, 1.0]) == 0.75
    a = example_result("one", ("a", "b"), ("a", "x"), ("a", "b", "x"), 100, 40)
    b = example_result("two", ("c",), ("c", "x"), ("c", "x"), 200, 100)
    result = aggregate([a, b])
    assert result.recall_at_k == {1: 0.75, 2: 0.75}
    assert result.expanded_gold_coverage == 1
    assert result.average_bridges == 0.5 and result.average_final_tables == 2.5
    assert result.mean_token_reduction_percent == 55
    assert result.median_token_reduction_percent == 55
    assert (
        result.min_token_reduction_percent == 50
        and result.max_token_reduction_percent == 60
    )
    assert result.mean_full_tokens == 150 and result.mean_pruned_tokens == 70
    assert token_reduction(10, 12).reduction_percent == -20
    with pytest.raises(ValueError):
        recall_at_k((), ("a",), 1)
    with pytest.raises(ValueError):
        recall_at_k(("a",), ("a",), 0)
    with pytest.raises(ValueError):
        macro_mean([])
    with pytest.raises(ValueError):
        token_reduction(0, 0)
    with pytest.raises(ValueError):
        token_reduction(1, -1)
    with pytest.raises(ValueError):
        aggregate([])
    with pytest.raises(ValueError):
        aggregate([a, b.model_copy(update={"recall_at_k": {3: 1.0}})])


def test_benchmark_is_fixed_and_covers_all_domains() -> None:
    raw = Path("eval/benchmarks/retrieval-v1.json").read_text()
    benchmark = Benchmark.model_validate_json(raw)
    assert len(benchmark.items) == 36
    assert len({i.domain for i in benchmark.items}) == 6
    assert {i.category for i in benchmark.items} == {
        "single",
        "direct",
        "multi",
        "cross",
        "bridge",
        "ambiguous",
    }
    assert len({i.id for i in benchmark.items}) == 36
    assert all(len(set(i.gold_tables)) == len(i.gold_tables) for i in benchmark.items)
    assert "sql" not in json.loads(raw)["items"][0]
    with pytest.raises(ValidationError):
        PruningSettings(table_top_k=10, max_expanded_tables=5)
