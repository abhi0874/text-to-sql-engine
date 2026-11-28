"""Bounded question-only requests and explicit public response shapes."""

from typing import Literal, Self
from uuid import UUID

from pydantic import Field, JsonValue, field_validator, model_validator

from text2sql.audit.models import AuditDetails, Frozen, Outcome
from text2sql.catalog.models import Table
from text2sql.pruning.models import PruningSettings, ScoredTable


class ApiSettings(PruningSettings):
    llm_provider: Literal["disabled", "ollama", "gemini"] = "disabled"

    @model_validator(mode="after")
    def api_boundaries(self) -> Self:
        if self.catalog_schemas != ("business",) or not self.embedding_local_files_only:
            raise ValueError(
                "API requires business-only catalog and offline model files"
            )
        return self


class QueryRequest(Frozen):
    question: str = Field(strict=True, min_length=1, max_length=4000)

    @field_validator("question")
    @classmethod
    def nonempty(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A business question is required")
        return value


class QueryResponse(AuditDetails):
    request_id: UUID
    outcome: Outcome
    columns: tuple[str, ...]
    rows: tuple[tuple[JsonValue, ...], ...]


class PublicError(Frozen):
    code: str
    message: str
    request_id: UUID | None = None


class SchemaTable(Frozen):
    metadata: Table
    description: str


class SchemaResponse(Frozen):
    schema_fingerprint: str
    tables: tuple[SchemaTable, ...]


class SearchResult(Frozen):
    match: ScoredTable
    description: str


class SearchResponse(Frozen):
    results: tuple[SearchResult, ...]


class ReadyResponse(Frozen):
    status: Literal["ready", "not_ready"]
    code: Literal["dependencies_ready", "dependency_unavailable"]
