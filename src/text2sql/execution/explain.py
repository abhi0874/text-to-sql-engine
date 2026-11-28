"""Strict extraction of PostgreSQL's non-ANALYZE top-level planner cost."""

import math

from text2sql.execution.models import ErrorCode, ExecutionFailure


def total_cost(document: object) -> float:
    if not isinstance(document, list) or len(document) != 1:
        raise ExecutionFailure(ErrorCode.EXPLAIN)
    root = document[0]
    if not isinstance(root, dict) or set(root) != {"Plan"}:
        raise ExecutionFailure(ErrorCode.EXPLAIN)
    plan = root["Plan"]
    if not isinstance(plan, dict) or not isinstance(plan.get("Node Type"), str):
        raise ExecutionFailure(ErrorCode.EXPLAIN)
    cost = plan.get("Total Cost")
    if not isinstance(cost, (int, float)) or isinstance(cost, bool):
        raise ExecutionFailure(ErrorCode.EXPLAIN)
    try:
        value = float(cost)
    except (OverflowError, ValueError):
        raise ExecutionFailure(ErrorCode.EXPLAIN) from None
    if not math.isfinite(value) or value < 0:
        raise ExecutionFailure(ErrorCode.EXPLAIN)
    return value


def check_cost(cost: float, maximum: float) -> None:
    if cost > maximum:
        raise ExecutionFailure(ErrorCode.COST)
