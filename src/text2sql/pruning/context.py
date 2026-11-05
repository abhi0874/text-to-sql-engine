"""The same compact schema serialization for full and pruned contexts."""

from text2sql.catalog.models import ForeignKey, Snapshot
from text2sql.pruning.graph import edge_key
from text2sql.pruning.models import SelectedColumn, SelectedTable, TableRef


def quote(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def qualified(schema: str, table: str) -> str:
    return quote(schema) + "." + quote(table)


def serialize(tables: tuple[SelectedTable, ...], edges: tuple[ForeignKey, ...]) -> str:
    lines = []
    for table in sorted(tables, key=lambda t: t.table.identity):
        columns = ", ".join(
            quote(c.metadata.name)
            + " "
            + c.metadata.type
            + ("" if c.metadata.nullable else " NOT NULL")
            for c in table.columns
        )
        pk = (
            " PK(" + ",".join(map(quote, table.primary_key)) + ")"
            if table.primary_key
            else ""
        )
        lines.append(
            qualified(table.table.schema_name, table.table.name)
            + "("
            + columns
            + ")"
            + pk
        )
    for edge in sorted(edges, key=edge_key):
        lines.append(
            "FK "
            + qualified(edge.source_schema, edge.source_table)
            + "("
            + ",".join(map(quote, edge.columns))
            + ") -> "
            + qualified(edge.target_schema, edge.target_table)
            + "("
            + ",".join(map(quote, edge.target_columns))
            + ")"
        )
    return "\n".join(lines)


def full_context(snapshot: Snapshot) -> str:
    tables = tuple(
        SelectedTable(
            table=TableRef(schema_name=t.schema_name, name=t.name),
            reason="semantic",
            primary_key=t.primary_key.columns if t.primary_key else (),
            columns=tuple(
                SelectedColumn(metadata=c, mandatory_reasons=())
                for c in sorted(t.columns, key=lambda c: (c.position, c.name))
            ),
        )
        for t in snapshot.tables
    )
    return serialize(
        tables, tuple(fk for t in snapshot.tables for fk in t.foreign_keys)
    )
