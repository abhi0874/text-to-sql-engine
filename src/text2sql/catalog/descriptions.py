"""Minimal completion protocol and reviewed, offline description provider."""

from importlib.resources import files
from typing import overload

from pydantic import TypeAdapter

from text2sql.catalog.models import CatalogObject, canonical, digest
from text2sql.errors import AppError
from text2sql.llm.client import LLMClient, Message, Request, Response


class CatalogError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(code="catalog_error", public_message=message, status_code=503)


class FixtureClient:
    def __init__(self, fixtures: dict[str, str] | None = None) -> None:
        self.fixtures = (
            fixtures
            if fixtures is not None
            else TypeAdapter(dict[str, str]).validate_json(
                files(__package__).joinpath("descriptions.json").read_text()
            )
        )
        self.calls = 0

    @overload
    def complete(self, prompt: str) -> str: ...

    @overload
    def complete(self, prompt: Request) -> Response: ...

    def complete(self, prompt: str | Request) -> str | Response:
        key = prompt if isinstance(prompt, str) else prompt.messages[0].content
        self.calls += 1
        if key not in self.fixtures or not self.fixtures[key].strip():
            raise CatalogError("A reviewed table description is missing.")
        if isinstance(prompt, str):
            return self.fixtures[key]
        return Response(
            text=self.fixtures[key],
            provider="fake",
            model="catalog-fixture",
            temperature=prompt.temperature,
            seed=prompt.seed,
        )


class Describer:
    def __init__(self, client: LLMClient, revision: str) -> None:
        self.client = client
        self.revision = revision
        self.calls = 0

    def describe(self, obj: CatalogObject) -> str:
        self.calls += 1
        if obj.column is None:
            text = self.client.complete(
                Request(
                    messages=(
                        Message(
                            role="user",
                            content=f"{obj.table.schema_name}.{obj.table.name}",
                        ),
                    )
                )
            ).text
            table = obj.table
            structure = "; ".join(
                f"{col.name}: {col.type}, "
                + ("nullable" if col.nullable else "required")
                + (f", default {col.default}" if col.default is not None else "")
                + (f", comment: {col.comment}" if col.comment else "")
                for col in sorted(table.columns, key=lambda c: (c.position, c.name))
            )
            keys = "; ".join(
                f"{fk.columns} references {fk.target_schema}.{fk.target_table}"
                f"{fk.target_columns}"
                for fk in sorted(table.foreign_keys, key=lambda f: f.name)
            )
            pk_columns = table.primary_key.columns if table.primary_key else ()
            return (
                f"{text} Columns: {structure}. Primary key: {pk_columns}. "
                f"Foreign keys: {keys or 'none'}. "
                f"Table comment: {table.comment or 'none'}."
            )
        col = obj.column
        parts = [
            f"{obj.table.schema_name}.{obj.table.name}.{col.name}: "
            f"PostgreSQL {col.type}.",
            "Nullable." if col.nullable else "Required (NOT NULL).",
        ]
        if col.default is not None:
            parts.append(f"Default expression: {col.default}.")
        if col.comment:
            parts.append(f"Database comment: {col.comment}")
        pk = obj.table.primary_key
        if pk and col.name in pk.columns:
            parts.append(f"Member of ordered primary key {pk.columns}.")
        for fk in obj.table.foreign_keys:
            if col.name in fk.columns:
                parts.append(
                    f"Foreign key {fk.columns} references "
                    f"{fk.target_schema}.{fk.target_table}{fk.target_columns}."
                )
        return " ".join(parts)


def fixture_describer() -> Describer:
    client = FixtureClient()
    return Describer(client, "structural-v1:" + digest(canonical(client.fixtures)))
