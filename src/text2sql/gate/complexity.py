"""Global join count; maximum query-node nesting including CTE/set branches."""

from sqlglot import exp

from text2sql.gate.models import Code, Rejected
from text2sql.gate.parser import QUERY
from text2sql.gate.policy import GatePolicy


def measure(tree: exp.Expr) -> tuple[int, int]:
    joins = depth = 0
    pending = [(tree, 0)]
    while pending:
        node, parent_depth = pending.pop()
        current = parent_depth + int(isinstance(node, QUERY))
        depth = max(depth, current)
        joins += int(isinstance(node, exp.Join))
        pending.extend((child, current) for child in node.iter_expressions())
    return joins, depth


def check_budget(joins: int, depth: int, policy: GatePolicy) -> None:
    if joins > policy.max_joins:
        raise Rejected(Code.JOINS)
    if depth > policy.max_query_depth:
        raise Rejected(Code.DEPTH)
