"""Immutable catalog metadata and canonical SHA-256 identities."""

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Column(Frozen):
    name: str
    type: str
    nullable: bool
    default: str | None = None
    position: int
    comment: str | None = None


class PrimaryKey(Frozen):
    name: str
    columns: tuple[str, ...]


class ForeignKey(Frozen):
    name: str
    source_schema: str
    source_table: str
    columns: tuple[str, ...]
    target_schema: str
    target_table: str
    target_columns: tuple[str, ...]


class Table(Frozen):
    schema_name: str
    name: str
    comment: str | None = None
    columns: tuple[Column, ...]
    primary_key: PrimaryKey | None = None
    foreign_keys: tuple[ForeignKey, ...] = ()

    def canonical(self) -> str:
        ordered = self.model_copy(
            update={
                "columns": tuple(
                    sorted(self.columns, key=lambda c: (c.position, c.name))
                ),
                "foreign_keys": tuple(sorted(self.foreign_keys, key=lambda f: f.name)),
            }
        )
        return canonical(ordered.model_dump(mode="json"))


class Snapshot(Frozen):
    database: str
    tables: tuple[Table, ...]

    @property
    def fingerprint(self) -> str:
        return digest(
            canonical(
                {
                    "database": self.database,
                    "tables": [
                        t.canonical()
                        for t in sorted(
                            self.tables, key=lambda t: (t.schema_name, t.name)
                        )
                    ],
                }
            )
        )


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CatalogObject(Frozen):
    identity: str
    kind: Literal["table", "column"]
    table: Table
    column: Column | None = None
    fingerprint: str


def objects(snapshot: Snapshot) -> dict[str, CatalogObject]:
    result = {}
    for table in snapshot.tables:
        identity = canonical([table.schema_name, table.name])
        result[identity] = CatalogObject(
            identity=identity,
            kind="table",
            table=table,
            fingerprint=digest(table.canonical()),
        )
        for column in table.columns:
            identity = canonical([table.schema_name, table.name, column.name])
            keys = [
                f.model_dump(mode="json")
                for f in sorted(table.foreign_keys, key=lambda f: f.name)
                if column.name in f.columns
            ]
            pk = table.primary_key
            metadata = {
                "column": column.model_dump(mode="json"),
                "fk": keys,
                "pk": pk.model_dump(mode="json")
                if pk and column.name in pk.columns
                else None,
            }
            result[identity] = CatalogObject(
                identity=identity,
                kind="column",
                table=table,
                column=column,
                fingerprint=digest(canonical(metadata)),
            )
    return dict(sorted(result.items()))


class Drift(Frozen):
    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: tuple[str, ...]
    unchanged: tuple[str, ...]


def diff(previous: dict[str, str], current: dict[str, str]) -> Drift:
    common = previous.keys() & current.keys()
    return Drift(
        added=tuple(sorted(current.keys() - previous.keys())),
        removed=tuple(sorted(previous.keys() - current.keys())),
        changed=tuple(sorted(k for k in common if previous[k] != current[k])),
        unchanged=tuple(sorted(k for k in common if previous[k] == current[k])),
    )
