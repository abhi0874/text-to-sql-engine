"""Literal-only row bounds. FETCH WITH TIES is deliberately unsupported."""

from sqlglot import exp

from text2sql.gate.models import Code, Rejected


def integer(node: exp.Expr | None) -> int:
    if not isinstance(node, exp.Literal) or node.is_string or not node.this.isdecimal():
        raise Rejected(Code.LIMIT)
    value = int(node.this)
    if value > 9_223_372_036_854_775_807:
        raise Rejected(Code.LIMIT)
    return value


def enforce(tree: exp.Expr, maximum: int) -> int:
    # Nested limits also must be syntactically safe literals, but are not capped.
    for node in tree.walk():
        if isinstance(node, exp.Offset):
            integer(node.expression)
        if isinstance(node, (exp.Limit, exp.Fetch)):
            options = node.args.get("limit_options")
            if options and (
                options.args.get("with_ties") or options.args.get("percent")
            ):
                raise Rejected(Code.LIMIT)
            count = (
                node.args.get("count")
                if isinstance(node, exp.Fetch)
                else node.expression
            )
            if isinstance(count, exp.Var) and count.name.upper() == "ALL":
                continue
            if isinstance(node, exp.Fetch) and count is None:
                continue  # PostgreSQL FETCH FIRST ROW ONLY means one row.
            integer(count)
    limit = tree.args.get("limit")
    value = maximum
    if isinstance(limit, exp.Fetch):
        value = min(
            integer(limit.args.get("count")) if limit.args.get("count") else 1, maximum
        )
    elif isinstance(limit, exp.Limit) and not isinstance(limit.expression, exp.Var):
        value = min(integer(limit.expression), maximum)
    tree.set("limit", exp.Limit(expression=exp.Literal.number(value)))
    return value
