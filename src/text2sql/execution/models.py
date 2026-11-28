"""Sanitized execution outcomes; no driver objects or raw error strings."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, JsonValue

from text2sql.gate.models import Violation


class ErrorCode(StrEnum):
    GATE = "gate_rejected"
    INVALID_GATE = "invalid_gate_result"
    EXPLAIN = "explain_failed"
    COST = "cost_limit_exceeded"
    TIMEOUT = "query_timeout"
    DATABASE = "database_execution_error"
    POOL = "pool_unavailable"
    INTERNAL = "internal_execution_error"


MESSAGES = {
    ErrorCode.GATE: "Query did not pass validation.",
    ErrorCode.INVALID_GATE: "Validation result is inconsistent.",
    ErrorCode.EXPLAIN: "Query plan could not be validated.",
    ErrorCode.COST: "Query exceeds the planner cost threshold.",
    ErrorCode.TIMEOUT: "Database statement was cancelled.",
    ErrorCode.DATABASE: "Database operation could not be completed.",
    ErrorCode.POOL: "Execution connections are unavailable.",
    ErrorCode.INTERNAL: "Query execution could not be completed.",
}


class ExecutionError(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    code: ErrorCode
    message: str


class ExecutionFailure(Exception):
    def __init__(self, code: ErrorCode) -> None:
        self.error = ExecutionError(code=code, message=MESSAGES[code])
        super().__init__(MESSAGES[code])


class ExecutionResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    success: bool
    error: ExecutionError | None = None
    gate_violations: tuple[Violation, ...] = ()
    safe_sql: str | None = None
    effective_limit: int | None = None
    columns: tuple[str, ...] = ()
    column_type_oids: tuple[int, ...] = ()
    rows: tuple[tuple[JsonValue, ...], ...] = ()
    returned_row_count: int = 0
    truncated: bool = False
    estimated_cost: float | None = None
    cost_threshold: float | None = None
