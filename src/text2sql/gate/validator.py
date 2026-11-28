"""Pure in-memory validation boundary. No query execution or connection inputs."""

from pathlib import Path

from sqlglot.errors import ErrorLevel

from text2sql.catalog.models import Snapshot
from text2sql.gate import complexity, functions, limit, parser
from text2sql.gate.models import Code, Rejected, ValidationResult
from text2sql.gate.policy import GatePolicy, load_policy
from text2sql.gate.resolver import Resolver


def validate(
    sql: str,
    snapshot: Snapshot,
    policy: GatePolicy | Path,
) -> ValidationResult:
    normalized = statement_type = None
    joins = depth = 0
    try:
        try:
            configured = (
                load_policy(policy)
                if isinstance(policy, Path)
                else (GatePolicy.model_validate(policy.model_dump()))
            )
        except Exception:
            raise Rejected(Code.POLICY) from None
        tree = parser.parse(sql)
        statement_type = type(tree).__name__
        normalized = tree.sql(dialect="postgres", unsupported_level=ErrorLevel.RAISE)
        joins, depth = complexity.measure(tree)
        parser.check_shape(tree)
        complexity.check_budget(joins, depth, configured)
        functions.check_functions(tree, configured)
        # Check row-bound expressions before the resolver interprets LIMIT ALL.
        effective = limit.enforce(tree, configured.max_limit)
        resolver = Resolver(snapshot, configured)
        resolver.query(tree)
        safe = tree.sql(dialect="postgres", unsupported_level=ErrorLevel.RAISE)
        # A second parse/resolution must be a fixed point. Never trust a serializer
        # that drops a policy-relevant construct or changes scope interpretation.
        final = parser.parse(safe)
        parser.check_shape(final)
        functions.check_functions(final, configured)
        if complexity.measure(final) != (joins, depth):
            raise Rejected(Code.INTERNAL)
        second = Resolver(snapshot, configured)
        second.query(final)
        if (
            limit.enforce(final, configured.max_limit) != effective
            or final.sql(dialect="postgres", unsupported_level=ErrorLevel.RAISE) != safe
            or resolver.referenced_tables != second.referenced_tables
            or resolver.referenced_columns != second.referenced_columns
        ):
            raise Rejected(Code.INTERNAL)
        return ValidationResult(
            accepted=True,
            original_sql=sql,
            normalized_sql=normalized,
            safe_sql=safe,
            statement_type=statement_type,
            referenced_tables=tuple(sorted(resolver.referenced_tables)),
            referenced_columns=tuple(sorted(resolver.referenced_columns)),
            join_count=joins,
            query_depth=depth,
            effective_limit=effective,
        )
    except Rejected as error:
        violation = error.violation
    except Exception:
        # Never log candidate SQL, credentials, raw parser/resolver exceptions.
        violation = Rejected(Code.INTERNAL).violation
    return ValidationResult(
        accepted=False,
        original_sql=sql,
        normalized_sql=normalized,
        statement_type=statement_type,
        violations=(violation,),
        join_count=joins,
        query_depth=depth,
    )
