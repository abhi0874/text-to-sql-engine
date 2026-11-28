"""Immutable in-memory retry results; no diagnostic strings from dependencies."""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from text2sql.execution.models import ErrorCode, ExecutionResult
from text2sql.gate.models import Code
from text2sql.generation.models import GenerationResult


class Category(StrEnum):
    SECURITY = "security"
    CORRECTABLE = "correctable"
    INFRASTRUCTURE = "infrastructure"
    INTERNAL = "internal"


class GenerationCode(StrEnum):
    PROVIDER = "provider_failure"
    OUTPUT = "output_format"
    INTERNAL = "orchestration_failure"


class Failure(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    code: Code | ErrorCode | GenerationCode
    category: Category


class RetryConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    max_retries: int = Field(default=2, strict=True, ge=0, le=5)


class PromptProvenance(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    version: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Attempt(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    attempt_index: int = Field(ge=0)
    generation: GenerationResult | None = None
    execution: ExecutionResult | None = None
    failure: Failure | None = None
    retry_allowed: bool = False
    # Outgoing correction for this failure, not the prompt that produced this SQL.
    correction: PromptProvenance | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if self.execution is not None and self.generation is None:
            raise ValueError("Execution requires a generated candidate")
        succeeded = self.execution is not None and self.execution.success
        if succeeded == (self.failure is not None):
            raise ValueError("Attempt must have exactly one success or failure")
        if self.retry_allowed and (
            self.failure is None
            or self.failure.category != Category.CORRECTABLE
            or self.execution is None
        ):
            raise ValueError("Only correctable execution failures allow retry")
        if self.correction is not None and not self.retry_allowed:
            raise ValueError("Correction requires an allowed retry")
        return self


class Status(StrEnum):
    SUCCESS = "success"
    SECURITY = "security_rejected"
    STOPPED = "nonretryable_failure"
    PROVIDER = "provider_failure"
    EXHAUSTED = "retry_exhausted"


class RunResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    question: str
    status: Status
    attempts: tuple[Attempt, ...] = Field(min_length=1)
    max_retries: int = Field(strict=True, ge=0, le=5)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if len(self.attempts) > self.max_retries + 1:
            raise ValueError("Retry budget exceeded")
        for index, attempt in enumerate(self.attempts):
            if attempt.attempt_index != index:
                raise ValueError("Attempt numbering must be contiguous from zero")
            if index < len(self.attempts) - 1 and attempt.correction is None:
                raise ValueError("Continuation requires an allowed correction")
        final = self.attempts[-1]
        if final.correction is not None:
            raise ValueError("Terminal attempt cannot create another correction")
        expected = Status.STOPPED
        if final.failure is None:
            expected = Status.SUCCESS
        elif final.failure.category == Category.SECURITY:
            expected = Status.SECURITY
        elif final.failure.code == GenerationCode.PROVIDER:
            expected = Status.PROVIDER
        elif final.retry_allowed and len(self.attempts) == self.max_retries + 1:
            expected = Status.EXHAUSTED
        if self.status != expected:
            raise ValueError("Final status contradicts history")
        return self

    @property
    def success(self) -> bool:
        return self.status == Status.SUCCESS

    @property
    def total_attempts(self) -> int:
        return len(self.attempts)

    @property
    def retries_used(self) -> int:
        return len(self.attempts) - 1

    @property
    def retry_exhausted(self) -> bool:
        return self.status == Status.EXHAUSTED

    @property
    def final_candidate_sql(self) -> str | None:
        generation = self.attempts[-1].generation
        return generation.candidate_sql if generation else None

    @property
    def final_execution(self) -> ExecutionResult | None:
        return self.attempts[-1].execution if self.success else None

    @property
    def safe_sql(self) -> str | None:
        execution = self.final_execution
        return execution.safe_sql if execution else None

    @property
    def final_failure(self) -> Failure | None:
        return self.attempts[-1].failure
