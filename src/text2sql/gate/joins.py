"""A conservative connecting-equality proof, without boolean theorem proving."""

from sqlglot import exp


def constrained(
    node: exp.Expr,
    prior: frozenset[str],
    joined: str,
    bindings: dict[int, frozenset[str]],
) -> bool:
    if isinstance(node, exp.Paren):
        return constrained(node.this, prior, joined, bindings)
    if isinstance(node, exp.And):
        return constrained(node.this, prior, joined, bindings) or constrained(
            node.expression, prior, joined, bindings
        )
    if isinstance(node, exp.Or):
        return constrained(node.this, prior, joined, bindings) and constrained(
            node.expression, prior, joined, bindings
        )
    if not isinstance(node, exp.EQ) or not (
        isinstance(node.this, exp.Column) and isinstance(node.expression, exp.Column)
    ):
        return False
    left = bindings.get(id(node.this), frozenset())
    right = bindings.get(id(node.expression), frozenset())
    return bool(left and right) and (
        (left <= prior and right == {joined}) or (right <= prior and left == {joined})
    )
