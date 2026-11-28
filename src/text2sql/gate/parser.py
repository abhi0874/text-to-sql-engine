"""Version-locked PostgreSQL parsing and explicit AST surface."""

from collections.abc import Callable
from importlib.metadata import version
from typing import Any

import sqlglot
from sqlglot import exp
from sqlglot.dialects.postgres import Postgres
from sqlglot.errors import ErrorLevel
from sqlglot.parsers.postgres import PostgresParser
from sqlglot.tokenizer_core import TokenType

from text2sql.gate.functions import SAFE_CLASSES
from text2sql.gate.models import Code, Rejected

SUPPORTED_VERSION = "30.29.0"
INSTALLED_VERSION = version("sqlglot")


class GatePostgres(Postgres):
    class Parser(PostgresParser):
        def _parse_function_call(
            self,
            functions: dict[str, Callable[..., Any]] | None = None,
            anonymous: bool = False,
            optional_parens: bool = True,
            any_token: bool = False,
        ) -> exp.Expr | None:
            # Upstream recognizes quoted built-in spellings case-insensitively.
            # PG does not. Preserve quoted function identity as Anonymous, and
            # never interpret a quoted column as a no-parentheses function.
            if self._curr and self._curr.token_type == TokenType.IDENTIFIER:
                if self._next.token_type != TokenType.L_PAREN:
                    return None
                anonymous = True
                optional_parens = False
            return super()._parse_function_call(
                functions, anonymous, optional_parens, any_token
            )

        def _warn_unsupported(self) -> None:
            # The upstream fallback warning includes candidate SQL. Commands are
            # still represented as AST nodes and rejected; emit no candidate text.
            return None


QUERY = (exp.Select, exp.Union, exp.Intersect, exp.Except)
# Unknown AST classes are rejected, including dialect extensions and commands.
SAFE_NODES = (
    frozenset(
        "Select Union Intersect Except Subquery With CTE From Table TableAlias Join "
        "Identifier Column Star Alias Literal Null Boolean Paren Tuple "
        "Where Group Having Order Ordered Distinct Limit Offset Fetch LimitOptions "
        "Window WindowSpec Filter WithinGroup "
        "And Or Not EQ NEQ GT GTE LT LTE Is In Between Like ILike Escape "
        "Add Sub Mul Div Mod Neg DPipe "
        "DataType DataTypeParam Var Interval Dot Anonymous".split()
    )
    | SAFE_CLASSES
)
SAFE_TYPES = frozenset(
    "BOOLEAN SMALLINT INT BIGINT DECIMAL FLOAT DOUBLE CHAR VARCHAR TEXT DATE "
    "TIME TIMETZ TIMESTAMP TIMESTAMPTZ INTERVAL".split()
)


def parse(sql: str) -> exp.Expr:
    if INSTALLED_VERSION != SUPPORTED_VERSION:
        raise Rejected(Code.INTERNAL)
    if len(sql) > 32_768:
        raise Rejected(Code.SIZE)
    try:
        statements = [
            s
            for s in sqlglot.parse(sql, read=GatePostgres, error_level=ErrorLevel.RAISE)
            if s is not None and not isinstance(s, exp.Semicolon)
        ]
    except Exception:
        raise Rejected(Code.PARSE) from None
    if len(statements) > 1:
        raise Rejected(Code.MULTIPLE)
    if not statements:
        raise Rejected(Code.PARSE)
    tree = statements[0]
    # Normalize identifiers ourselves: sqlglot's optimizer honors user comments
    # containing case_sensitive metadata. Security decisions must not honor them.
    for node in tree.walk():
        node.comments = None
        node.meta.clear()
        if isinstance(node, exp.Identifier):
            if len(node.name.encode("utf-8")) > 63 or "\x00" in node.name:
                raise Rejected(Code.SCOPE)
            if not node.quoted:
                if not node.name.isascii():
                    raise Rejected(Code.UNSUPPORTED)
                node.set("this", node.name.lower())
    return tree


def check_shape(tree: exp.Expr) -> None:
    if not isinstance(tree, QUERY):
        raise Rejected(Code.STATEMENT)
    nodes = list(tree.walk())
    if len(nodes) > 4096:
        raise Rejected(Code.SIZE)
    for node in nodes:
        if isinstance(node, (exp.DDL, exp.DML, exp.Command)):
            raise Rejected(Code.MUTATION)
        if isinstance(node, exp.Into):
            raise Rejected(Code.INTO)
        if isinstance(node, exp.Lock):
            raise Rejected(Code.LOCK)
        if isinstance(node, exp.With) and node.args.get("recursive"):
            raise Rejected(Code.UNSUPPORTED)
    for node in nodes:
        if type(node).__name__ not in SAFE_NODES:
            raise Rejected(Code.UNSUPPORTED)
        if isinstance(node, exp.DataType) and node.this.name not in SAFE_TYPES:
            raise Rejected(Code.UNSUPPORTED)
        if isinstance(node, exp.Table):
            if not isinstance(node.this, exp.Identifier) or any(
                v
                for k, v in node.args.items()
                if k not in {"this", "db", "alias", "catalog"}
            ):
                raise Rejected(Code.SOURCE)
        if isinstance(node, exp.Select):
            allowed = {
                "expressions",
                "from_",
                "joins",
                "with_",
                "where",
                "group",
                "having",
                "order",
                "distinct",
                "limit",
                "offset",
                "windows",
            }
            if any(v for k, v in node.args.items() if k not in allowed):
                raise Rejected(Code.UNSUPPORTED)
        if isinstance(node, exp.Star) and any(node.args.values()):
            raise Rejected(Code.UNSUPPORTED)
        if isinstance(node, exp.Group) and any(
            v for k, v in node.args.items() if k != "expressions"
        ):
            raise Rejected(Code.UNSUPPORTED)
        if isinstance(node, exp.SetOperation) and any(
            v
            for k, v in node.args.items()
            if k
            not in {
                "this",
                "expression",
                "distinct",
                "with_",
                "order",
                "limit",
                "offset",
            }
        ):
            raise Rejected(Code.UNSUPPORTED)
