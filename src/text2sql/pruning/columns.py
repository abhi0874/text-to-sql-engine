"""Semantic column budgets never remove required PK or selected join columns."""

from text2sql.catalog.models import Snapshot, canonical
from text2sql.pruning.graph import endpoints
from text2sql.pruning.models import (
    Expansion,
    PruningError,
    PruningSettings,
    ScoredColumn,
    SelectedColumn,
    SelectedTable,
    TableRef,
)


def select_columns(
    snapshot: Snapshot,
    expansion: Expansion,
    scores: tuple[ScoredColumn, ...],
    settings: PruningSettings,
) -> tuple[SelectedTable, ...]:
    metadata = {canonical([t.schema_name, t.name]): t for t in snapshot.tables}
    mandatory: dict[str, dict[str, set[str]]] = {key: {} for key in expansion.table_ids}
    for key in expansion.table_ids:
        pk = metadata[key].primary_key
        if pk:
            for name in pk.columns:
                mandatory[key].setdefault(name, set()).add("primary_key")
    for edge in expansion.edges:
        source, target = endpoints(edge)
        for key, names in ((source, edge.columns), (target, edge.target_columns)):
            for name in names:
                mandatory[key].setdefault(name, set()).add("join:" + edge.name)
    result = []
    for key in expansion.table_ids:
        table = metadata[key]
        known = {c.name: c for c in table.columns}
        required = mandatory[key]
        if (
            not required.keys() <= known.keys()
            or len(required) > settings.max_columns_per_table
        ):
            raise PruningError(
                "Mandatory join/key columns exceed the column budget or schema."
            )
        ranked = sorted(
            (s for s in scores if s.table.identity == key),
            key=lambda s: (s.distance, s.name),
        )
        if any(s.name not in known for s in ranked):
            raise PruningError("Column ranking contains an unknown column.")
        similarities = {s.name: s.similarity for s in ranked}
        bridge = key in expansion.bridge_ids
        budget = (
            settings.bridge_column_candidates
            if bridge
            else settings.column_candidates_per_table
        )
        optional = list(dict.fromkeys(s.name for s in ranked if s.name not in required))
        selected = set(required) | set(
            optional[: min(budget, settings.max_columns_per_table - len(required))]
        )
        result.append(
            SelectedTable(
                table=TableRef(schema_name=table.schema_name, name=table.name),
                reason="bridge" if bridge else "semantic",
                primary_key=table.primary_key.columns if table.primary_key else (),
                columns=tuple(
                    SelectedColumn(
                        metadata=c,
                        mandatory_reasons=tuple(sorted(required.get(c.name, set()))),
                        similarity=similarities.get(c.name),
                    )
                    for c in sorted(table.columns, key=lambda c: (c.position, c.name))
                    if c.name in selected
                ),
            )
        )
    return tuple(result)
