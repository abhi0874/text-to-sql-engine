"""Conservative allow-list of reviewed feedback; security classification wins."""

from text2sql.execution.models import ErrorCode, ExecutionFailure, ExecutionResult
from text2sql.gate.models import DETAILS, Code, Rejected
from text2sql.gate.models import Category as GateCategory
from text2sql.retry.models import Category, Failure

FEEDBACK: dict[Code | ErrorCode, str] = {
    Code.TABLE: "Use only tables shown in the supplied schema context.",
    Code.COLUMN: "Use only columns shown in the supplied schema context.",
    Code.AMBIGUOUS: "Qualify ambiguous column references with the correct table alias.",
    Code.SCOPE: "Use valid table aliases and references within their query scope.",
    Code.JOINS: "Simplify the query to use fewer joins while preserving its meaning.",
    Code.DEPTH: "Reduce query nesting while preserving the requested result.",
    Code.LIMIT: "Use a nonnegative integer LIMIT of at most 100 without OFFSET.",
    ErrorCode.COST: "The query exceeded the allowed cost. Produce a simpler query.",
    ErrorCode.TIMEOUT: "The query exceeded the time limit. Reduce its work.",
}


def feedback_for(failure: Failure) -> str | None:
    if failure.category != Category.CORRECTABLE:
        return None
    if isinstance(failure.code, (Code, ErrorCode)):
        return FEEDBACK.get(failure.code)
    return None


def classify(result: ExecutionResult) -> Failure | None:
    # Never trust a conflicting caller-supplied category over the gate taxonomy.
    for violation in result.gate_violations:
        if (
            violation.category == GateCategory.SECURITY
            or DETAILS[violation.code][0] == GateCategory.SECURITY
        ):
            return Failure(code=violation.code, category=Category.SECURITY)
    internal = Failure(code=ErrorCode.INVALID_GATE, category=Category.INTERNAL)
    if result.success:
        return (
            internal
            if result.error or result.gate_violations or not result.safe_sql
            else None
        )
    if result.error is None:
        return internal
    code = result.error.code
    if code == ErrorCode.GATE:
        if not result.gate_violations:
            return internal
        for violation in result.gate_violations:
            if (
                violation.category != GateCategory.CORRECTNESS
                or DETAILS[violation.code][0] != GateCategory.CORRECTNESS
                or violation.code not in FEEDBACK
            ):
                return Failure(code=violation.code, category=Category.INTERNAL)
        return Failure(
            code=result.gate_violations[0].code, category=Category.CORRECTABLE
        )
    if result.gate_violations:
        return internal
    if code in {ErrorCode.COST, ErrorCode.TIMEOUT}:
        return Failure(code=code, category=Category.CORRECTABLE)
    if code in {ErrorCode.POOL, ErrorCode.DATABASE}:
        return Failure(code=code, category=Category.INFRASTRUCTURE)
    return Failure(code=code, category=Category.INTERNAL)


def sanitized_failure(result: ExecutionResult) -> ExecutionResult:
    """Retain stable codes only; discard injected messages/locations and plan data."""
    code = result.error.code if result.error else ErrorCode.INVALID_GATE
    return ExecutionResult(
        success=False,
        error=ExecutionFailure(code).error,
        gate_violations=tuple(
            Rejected(violation.code).violation for violation in result.gate_violations
        ),
    )
