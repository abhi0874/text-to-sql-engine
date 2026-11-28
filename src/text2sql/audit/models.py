"""Audit metadata without raw prompts, responses or dependency diagnostics."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Outcome(StrEnum):
    STARTED = "started"
    SUCCESS = "success"
    PRUNING = "pruning_failed"
    GENERATION = "generation_failed"
    SECURITY = "security_rejected"
    EXHAUSTED = "retry_exhausted"
    EXECUTION = "execution_failed"
    PROVIDER = "provider_failed"
    INFRASTRUCTURE = "infrastructure_failed"
    INTERNAL = "internal_failed"


class ViolationSummary(Frozen):
    code: str
    category: str


class ValidationSummary(Frozen):
    accepted: bool | None = None
    violations: tuple[ViolationSummary, ...] = ()


class AttemptSummary(Frozen):
    attempt_index: int
    candidate_sql: str | None
    prompt_version: str | None
    prompt_sha256: str | None
    provider: str | None
    model: str | None
    temperature: float | None
    seed: int | None
    failure_code: str | None
    failure_category: str | None
    retry_allowed: bool
    correction_version: str | None
    correction_sha256: str | None
    success: bool


class AuditDetails(Frozen):
    retrieved_tables: tuple[str, ...] = ()
    candidate_sql: str | None = None
    safe_sql: str | None = None
    validation: ValidationSummary = Field(default_factory=ValidationSummary)
    retries_used: int = 0
    attempts: tuple[AttemptSummary, ...] = ()
    row_count: int = 0
    truncated: bool = False
    estimated_cost: float | None = None
    error_code: str | None = None


class AuditRecord(Frozen):
    request_id: UUID
    created_at: datetime
    completed_at: datetime | None
    question: str
    outcome: Outcome
    duration_ms: float | None
    details: AuditDetails


class AuditPage(Frozen):
    records: tuple[AuditRecord, ...]
    next_cursor: UUID | None
