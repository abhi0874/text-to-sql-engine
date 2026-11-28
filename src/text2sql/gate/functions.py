"""Reviewed analytic built-ins plus a policy blocklist; no catalog function lookup."""

from sqlglot import exp

from text2sql.gate.models import Code, Rejected
from text2sql.gate.policy import GatePolicy

# Exact sqlglot 30.29 node classes, not a permissive Func base-class check.
SAFE_CLASSES = frozenset(
    "And Or Count Sum Avg Min Max Coalesce Nullif Case If Lower Upper Length Round Abs "
    "TimestampTrunc DateTrunc Extract CurrentDate CurrentTimestamp CurrentTime "
    "RowNumber Rank DenseRank Lag Lead FirstValue LastValue NthValue Ntile "
    "Cast Ceil Floor Sqrt Power Mod Concat ConcatWs Substring Trim LTrim RTrim "
    "Replace Greatest Least Stddev StddevPop StddevSamp Variance VariancePop "
    "ArrayAgg PercentileCont PercentileDisc Booland Boolor Exists".split()
)
# Qualified calls parse as Anonymous even when unqualified calls have special nodes.
SAFE_NAMES = frozenset(
    "count sum avg min max lower upper length round abs date_trunc date_part "
    "row_number rank dense_rank lag lead first_value last_value nth_value ntile "
    "ceil ceiling floor sqrt power mod concat concat_ws substr substring trim "
    "btrim ltrim rtrim replace stddev stddev_pop stddev_samp variance var_pop "
    "var_samp array_agg percentile_cont percentile_disc bool_and bool_or".split()
)


POSTGRES_NAMES = {
    "TimestampTrunc": ("date_trunc",),
    "Booland": ("bool_and",),
    "Boolor": ("bool_or",),
}


def check_functions(tree: exp.Expr, policy: GatePolicy) -> None:
    for node in tree.walk():
        if isinstance(node, exp.Func):
            name = node.name if isinstance(node, exp.Anonymous) else node.sql_name()
            # Conservative blocking even for quoted mixed-case names that PG may not
            # resolve. No dangerous case variant becomes an approved built-in.
            folded = name.lower()
            identities = (
                (folded,)
                if isinstance(node, exp.Anonymous)
                else (
                    *(n.lower() for n in node.sql_names()),
                    *POSTGRES_NAMES.get(type(node).__name__, ()),
                )
            )
            if any(
                n.startswith(p[:-1]) if p.endswith("*") else n == p
                for p in policy.blocked_functions
                for n in identities
            ):
                raise Rejected(Code.FUNCTION)
            if isinstance(node, exp.Anonymous):
                if folded not in SAFE_NAMES:
                    raise Rejected(Code.FUNCTION)
                if isinstance(node.this, exp.Identifier) and node.this.quoted:
                    if name != folded:
                        raise Rejected(Code.FUNCTION)
            elif type(node).__name__ not in SAFE_CLASSES:
                raise Rejected(Code.FUNCTION)
        if isinstance(node, exp.Dot):
            if not (
                isinstance(node.this, exp.Identifier)
                and node.this.name == "pg_catalog"
                and isinstance(node.expression, exp.Anonymous)
                and not isinstance(node.parent, exp.Dot)
            ):
                raise Rejected(Code.FUNCTION)
