"""Executable contracts for the verified sqlglot release and PostgreSQL dialect."""

from sqlglot import exp, parse_one
from sqlglot.optimizer.scope import Scope, traverse_scope

from text2sql.gate.parser import INSTALLED_VERSION, SUPPORTED_VERSION, parse


def test_ast_and_scope_contract() -> None:
    assert INSTALLED_VERSION == SUPPORTED_VERSION == "30.29.0"
    tree = parse('WITH x(k) AS (SELECT "id" FROM BUSINESS.customers) SELECT k FROM x')
    scopes = traverse_scope(tree)
    assert len(scopes) == 2
    assert isinstance(scopes[0].selected_sources["customers"][1], exp.Table)
    assert isinstance(scopes[1].selected_sources["x"][1], Scope)
    assert scopes[0].outer_columns == ["k"]
    assert scopes[0].columns[0].name == "id"
    assert isinstance(parse("SELECT 1 UNION SELECT 2"), exp.Union)
    assert isinstance(parse("SELECT 1 INTO x").args["into"], exp.Into)
    assert isinstance(parse("SELECT 1 FOR SHARE").args["locks"][0], exp.Lock)
    assert isinstance(parse("SELECT 1 FETCH FIRST 1 ROW ONLY").args["limit"], exp.Fetch)
    assert isinstance(parse("SELECT 1 LIMIT ALL").args["limit"].expression, exp.Var)
    function = parse('SELECT "pg_catalog"."pg_sleep"(1)').expressions[0]
    assert isinstance(function, exp.Dot) and isinstance(
        function.expression, exp.Anonymous
    )
    for sql, cls in (
        ("DELETE FROM business.orders RETURNING id", exp.Delete),
        ("UPDATE business.orders SET id=1 RETURNING id", exp.Update),
        ("INSERT INTO business.orders(id) VALUES(1) RETURNING id", exp.Insert),
    ):
        tree = parse_one(f"WITH x AS ({sql}) SELECT * FROM x", read="postgres")
        assert tree.find(cls) is not None
        assert len(traverse_scope(tree)) == 1  # Scope walk alone misses mutation.
