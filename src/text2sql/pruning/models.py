"""Typed pruning configuration and inspectable results."""

from typing import Literal, Self

from pydantic import Field, model_validator

from text2sql.catalog.embeddings import CatalogSettings
from text2sql.catalog.models import Column, ForeignKey, Frozen, canonical
from text2sql.errors import AppError


class PruningError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(code="pruning_error", public_message=message, status_code=503)


class PruningSettings(CatalogSettings):
    table_top_k: int = Field(default=5, ge=1, le=50)
    max_join_hops: int = Field(default=3, ge=0, le=8)
    max_expanded_tables: int = Field(default=12, ge=1, le=100)
    column_candidates_per_table: int = Field(default=2, ge=0, le=20)
    bridge_column_candidates: int = Field(default=0, ge=0, le=20)
    max_columns_per_table: int = Field(default=8, ge=1, le=100)

    @model_validator(mode="after")
    def valid_budgets(self) -> Self:
        if self.table_top_k > self.max_expanded_tables:
            raise ValueError("Final table budget must accommodate semantic top-k")
        return self


class TableRef(Frozen):
    schema_name: str
    name: str

    @property
    def identity(self) -> str:
        return canonical([self.schema_name, self.name])

    @property
    def label(self) -> str:
        return f"{self.schema_name}.{self.name}"


class ScoredTable(Frozen):
    table: TableRef
    distance: float = Field(allow_inf_nan=False)
    similarity: float = Field(allow_inf_nan=False)


class ScoredColumn(Frozen):
    table: TableRef
    name: str
    distance: float = Field(allow_inf_nan=False)
    similarity: float = Field(allow_inf_nan=False)


class JoinPath(Frozen):
    tables: tuple[str, ...]
    edges: tuple[ForeignKey, ...]


class Expansion(Frozen):
    table_ids: tuple[str, ...]
    bridge_ids: tuple[str, ...]
    paths: tuple[JoinPath, ...]
    edges: tuple[ForeignKey, ...]
    components: tuple[tuple[str, ...], ...]
    unconnected_semantic_ids: tuple[str, ...]


class SelectedColumn(Frozen):
    metadata: Column
    mandatory_reasons: tuple[str, ...]
    similarity: float | None = None


class SelectedTable(Frozen):
    table: TableRef
    reason: Literal["semantic", "bridge"]
    primary_key: tuple[str, ...]
    columns: tuple[SelectedColumn, ...]


class PrunedSchema(Frozen):
    question: str
    schema_fingerprint: str
    candidates: tuple[ScoredTable, ...]
    expansion: Expansion
    tables: tuple[SelectedTable, ...]
    context: str
    full_context: str
    table_count: int
    column_count: int
    mandatory_column_count: int
    table_budget: int
    column_budget: int
    optional_column_budget: int
