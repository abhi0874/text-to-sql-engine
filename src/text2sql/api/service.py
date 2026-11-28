"""Audit-first query coordination; generation/execution belong to Step 7."""

import logging
from time import perf_counter
from uuid import UUID

from text2sql.api.errors import ApiError
from text2sql.api.models import QueryResponse
from text2sql.api.runtime import Runtime
from text2sql.audit.models import (
    AttemptSummary,
    AuditDetails,
    Outcome,
    ValidationSummary,
    ViolationSummary,
)
from text2sql.execution.models import ErrorCode, ExecutionFailure
from text2sql.gate.models import Code
from text2sql.generation.models import GenerationRequest
from text2sql.llm.client import LLMError
from text2sql.retry.models import Category, GenerationCode, RunResult, Status

logger = logging.getLogger(__name__)


def outcome_for(result: RunResult) -> tuple[Outcome, int]:
    if result.success:
        return Outcome.SUCCESS, 200
    if result.status == Status.SECURITY:
        return Outcome.SECURITY, 422
    if result.status == Status.EXHAUSTED:
        return Outcome.EXHAUSTED, 422
    if result.status == Status.PROVIDER:
        return Outcome.PROVIDER, 503
    failure = result.final_failure
    if failure and failure.code == GenerationCode.OUTPUT:
        return Outcome.GENERATION, 422
    if failure and failure.category == Category.INFRASTRUCTURE:
        return Outcome.INFRASTRUCTURE, 503
    if failure and isinstance(failure.code, Code):
        return Outcome.EXECUTION, 422
    return Outcome.INTERNAL, 500


def summarize(result: RunResult, tables: tuple[str, ...]) -> AuditDetails:
    attempts = []
    for attempt in result.attempts:
        generation = attempt.generation
        completion = generation.completion if generation else None
        correction = attempt.correction
        attempts.append(
            AttemptSummary(
                attempt_index=attempt.attempt_index,
                candidate_sql=generation.candidate_sql if generation else None,
                prompt_version=generation.prompt_version if generation else None,
                prompt_sha256=generation.prompt_sha256 if generation else None,
                provider=completion.provider if completion else None,
                model=completion.model if completion else None,
                temperature=completion.temperature if completion else None,
                seed=completion.seed if completion else None,
                failure_code=attempt.failure.code.value if attempt.failure else None,
                failure_category=attempt.failure.category.value
                if attempt.failure
                else None,
                retry_allowed=attempt.retry_allowed,
                correction_version=correction.version if correction else None,
                correction_sha256=correction.sha256 if correction else None,
                success=attempt.execution is not None and attempt.execution.success,
            )
        )
    final = result.attempts[-1]
    execution = result.final_execution
    accepted = None
    if execution:
        accepted = True
    elif final.execution and final.execution.error:
        code = final.execution.error.code
        if code == ErrorCode.GATE:
            accepted = False
        elif code in {
            ErrorCode.COST,
            ErrorCode.TIMEOUT,
            ErrorCode.DATABASE,
            ErrorCode.POOL,
        }:
            accepted = True
    return AuditDetails(
        retrieved_tables=tables,
        candidate_sql=result.final_candidate_sql,
        safe_sql=result.safe_sql,
        validation=ValidationSummary(
            accepted=accepted,
            violations=tuple(
                ViolationSummary(code=v.code.value, category=v.category.value)
                for v in (final.execution.gate_violations if final.execution else ())
            ),
        ),
        retries_used=result.retries_used,
        attempts=tuple(attempts),
        row_count=execution.returned_row_count if execution else 0,
        truncated=execution.truncated if execution else False,
        estimated_cost=execution.estimated_cost if execution else None,
        error_code=result.final_failure.code.value if result.final_failure else None,
    )


def query(runtime: Runtime, question: str, request_id: UUID) -> QueryResponse:
    started = perf_counter()
    try:
        runtime.audit.start(request_id, question)
    except Exception:
        logger.warning("Audit start failed")
        raise ApiError("audit_unavailable", 503, request_id) from None
    details = AuditDetails()
    result = None
    try:
        pruned = runtime.prune(question)
    except Exception:
        outcome, status = Outcome.PRUNING, 503
        details = AuditDetails(error_code=outcome.value)
    else:
        tables = tuple(t.table.label for t in pruned.tables)
        try:
            result = runtime.run(
                GenerationRequest(question=question, pruned_schema=pruned)
            )
            outcome, status = outcome_for(result)
            details = summarize(result, tables)
        except LLMError:
            outcome, status = Outcome.PROVIDER, 503
            details = AuditDetails(retrieved_tables=tables, error_code=outcome.value)
        except ExecutionFailure:
            outcome, status = Outcome.INFRASTRUCTURE, 503
            details = AuditDetails(retrieved_tables=tables, error_code=outcome.value)
        except Exception:
            outcome, status = Outcome.INTERNAL, 500
            details = AuditDetails(retrieved_tables=tables, error_code=outcome.value)
    try:
        runtime.audit.finish(
            request_id, outcome, details, (perf_counter() - started) * 1000
        )
    except Exception:
        logger.warning("Audit finalization failed")
        raise ApiError("audit_unavailable", 503, request_id) from None
    if outcome != Outcome.SUCCESS:
        raise ApiError(outcome.value, status, request_id)
    assert result is not None and result.final_execution is not None
    return QueryResponse(
        **details.model_dump(),
        request_id=request_id,
        outcome=outcome,
        columns=result.final_execution.columns,
        rows=result.final_execution.rows,
    )
