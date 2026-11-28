from pathlib import Path

import pytest
import sqlglot

from text2sql.catalog.models import Snapshot
from text2sql.gate import validate
from text2sql.gate.models import Category, Code
from text2sql.gate.policy import GatePolicy
from text2sql.gate.resolver import Resolver


def joined(n: int) -> str:
    return "SELECT a0.id FROM business.customers a0 " + " ".join(
        f"JOIN business.customers a{i} ON a{i - 1}.id=a{i}.id" for i in range(1, n + 1)
    )


def nested(n: int) -> str:
    sql = "SELECT id FROM business.customers"
    for i in range(n - 1):
        sql = f"SELECT id FROM ({sql}) q{i}"
    return sql


def test_global_join_depth_boundaries(
    gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    for sql, allowed, code, count in (
        (joined(8), True, Code.JOINS, 8),
        (joined(9), False, Code.JOINS, 9),
        (nested(8), True, Code.DEPTH, 8),
        (nested(9), False, Code.DEPTH, 9),
        (f"WITH x AS ({joined(5)}) {joined(4)}", False, Code.JOINS, 9),
    ):
        result = validate(sql, gate_snapshot, gate_policy)
        assert result.accepted == allowed, result.violations
        assert (
            result.join_count if code == Code.JOINS else result.query_depth
        ) == count
        if not allowed:
            assert result.violations[0].code == code


@pytest.mark.parametrize(
    "clause,expected",
    [
        ("", 100),
        ("LIMIT 0", 0),
        ("LIMIT 10", 10),
        ("LIMIT 100", 100),
        ("LIMIT 1000", 100),
        ("LIMIT ALL", 100),
        ("FETCH FIRST ROW ONLY", 1),
        ("FETCH FIRST 200 ROWS ONLY", 100),
        ("LIMIT 10 OFFSET 2", 10),
    ],
)
def test_limit(
    clause: str, expected: int, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    result = validate(
        "SELECT id FROM business.customers " + clause, gate_snapshot, gate_policy
    )
    assert result.accepted and result.effective_limit == expected
    assert result.safe_sql and f"LIMIT {expected}" in result.safe_sql
    if "OFFSET" in clause:
        assert "OFFSET 2" in result.safe_sql


def test_nested_limits_and_metadata(
    gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    result = validate(
        "SELECT id FROM (SELECT id FROM business.customers LIMIT 1000) q",
        gate_snapshot,
        gate_policy,
    )
    assert result.accepted and result.safe_sql
    assert "LIMIT 1000" in result.safe_sql
    assert result.referenced_tables == ("business.customers",)
    assert result.referenced_columns == ("business.customers.id",)
    assert validate(
        "SELECT ID /* sqlglot.meta case_sensitive */ FROM BUSINESS.CUSTOMERS",
        gate_snapshot,
        gate_policy,
    ).accepted


@pytest.mark.parametrize(
    "sql",
    [
        "WITH RECURSIVE x AS (SELECT 1) SELECT * FROM x",
        "SELECT * FROM generate_series(1,3)",
        "SELECT * FROM business.customers c JOIN LATERAL (SELECT c.id) x ON TRUE",
        "SELECT * FROM (VALUES(1)) x(id)",
        "SELECT DISTINCT ON (id) id FROM business.customers",
        "SELECT sum(id) OVER w FROM business.customers WINDOW w AS (ORDER BY id)",
        "SELECT id FROM business.customers GROUP BY ROLLUP(id)",
        "SELECT id::regclass FROM business.customers",
        "SELECT * FROM business.customers TABLESAMPLE SYSTEM(1)",
        "SELECT * FROM (SELECT count(*) FROM business.orders) q",
    ],
)
def test_explicit_unsupported(
    sql: str, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    result = validate(sql, gate_snapshot, gate_policy)
    assert not result.accepted and result.violations


@pytest.mark.parametrize(
    "sql,allowed",
    [
        ("SELECT id AS x FROM business.customers ORDER BY x", True),
        ("SELECT id AS x FROM business.customers GROUP BY x", True),
        ("SELECT id AS x FROM business.customers WHERE x=1", False),
        ("SELECT id AS x FROM business.customers HAVING x=1", False),
        ("SELECT id AS x FROM business.customers ORDER BY x+1", False),
        ("SELECT id AS x, name AS x FROM business.customers ORDER BY x", False),
        (
            "SELECT c.id FROM business.customers c WHERE EXISTS (SELECT"
            " 1 FROM business.orders o WHERE o.customer_id=c.id)",
            True,
        ),
        (
            "SELECT c.id FROM business.customers c WHERE EXISTS (SELECT"
            " 1 FROM business.orders c WHERE c.territory_id=1)",
            False,
        ),
        (
            "SELECT q.id FROM business.customers c JOIN (SELECT c.id) q ON c.id=q.id",
            False,
        ),
        ("SELECT business.customers.id FROM business.customers", True),
        ("SELECT pg_catalog.customers.id FROM business.customers", False),
        (
            "WITH x AS (SELECT id FROM business.customers), x AS (SELEC"
            "T id FROM business.orders) SELECT id FROM x",
            False,
        ),
        (
            "WITH x AS (SELECT id FROM y), y AS (SELECT id FROM busines"
            "s.orders) SELECT id FROM x",
            False,
        ),
        (
            "WITH x(k) AS (SELECT id, name FROM business.customers) SEL"
            "ECT k, name FROM x",
            True,
        ),
        ("WITH x(k,z,w) AS (SELECT id FROM business.customers) SELECT k FROM x", False),
        (
            "SELECT * FROM business.customers c JOIN business.orders o "
            "USING(id) JOIN business.invoices i USING(id)",
            True,
        ),
        (
            "SELECT * FROM business.customers c JOIN business.orders o "
            "ON (c.id=o.customer_id) OR (c.id=o.id)",
            True,
        ),
        (
            "SELECT * FROM business.customers c JOIN business.orders o "
            "ON (c.id=o.customer_id) AND TRUE",
            True,
        ),
        (
            "SELECT id FROM business.customers UNION SELECT id, name FR"
            "OM business.orders",
            False,
        ),
        (
            "SELECT id FROM business.customers UNION SELECT id FROM bus"
            "iness.orders ORDER BY missing",
            False,
        ),
    ],
)
def test_scope_boundaries(
    sql: str, allowed: bool, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    result = validate(sql, gate_snapshot, gate_policy)
    assert result.accepted == allowed, result.violations


def test_ambiguous_catalog_and_corrupt_snapshot(
    gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    table = gate_snapshot.tables[0]
    other = table.model_copy(update={"schema_name": "analytics"})
    snapshot = gate_snapshot.model_copy(
        update={"tables": (*gate_snapshot.tables, other)}
    )
    policy = gate_policy.model_copy(
        update={"allowed_schemas": ("business", "analytics")}
    )
    assert (
        validate("SELECT * FROM regions", snapshot, policy).violations[0].code
        == Code.SCOPE
    )
    duplicate = gate_snapshot.model_copy(
        update={"tables": (*gate_snapshot.tables, table)}
    )
    assert not validate("SELECT 1", duplicate, gate_policy).accepted


def test_internal_failure_sanitized(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("secret diagnostic must not escape")

    monkeypatch.setattr(Resolver, "query", broken)
    result = validate("SELECT 1", gate_snapshot, gate_policy)
    assert result.violations[0].code == Code.INTERNAL
    assert result.violations[0].category == Category.INTERNAL
    assert "secret" not in result.model_dump_json()
    assert not result.accepted and result.safe_sql is None


def test_parser_failure_sanitized(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("secret parser diagnostic")

    monkeypatch.setattr(sqlglot, "parse", broken)
    result = validate("SELECT 1", gate_snapshot, gate_policy)
    assert result.violations[0].code == Code.PARSE
    assert "secret" not in result.model_dump_json()


def test_no_io_dependency(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    import socket

    import psycopg

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("The validator attempted I/O")

    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(Path, "read_text", forbidden)
    assert validate(
        "SELECT id FROM business.customers", gate_snapshot, gate_policy
    ).accepted
    # Architectural check: no execution or network module belongs to the gate.
    import ast

    for file in Path("src/text2sql/gate").glob("*.py"):
        with file.open() as stream:
            module = ast.parse(stream.read())
        names = [
            n.module or "" for n in ast.walk(module) if isinstance(n, ast.ImportFrom)
        ]
        names += [
            a.name
            for n in ast.walk(module)
            if isinstance(n, ast.Import)
            for a in n.names
        ]
        assert all(
            not n.startswith(
                ("psycopg", "socket", "httpx", "text2sql.db", "text2sql.pruning")
            )
            for n in names
        )


@pytest.mark.parametrize(
    "sql,code",
    [
        (
            "SELECT * FROM (SELECT 1 AS k) a JOIN (SELECT 1 AS k) b ON a.k=b.k",
            Code.CARTESIAN,
        ),
        (
            "SELECT * FROM (SELECT 1 AS k) a JOIN (SELECT 1 AS k) b USING(k)",
            Code.CARTESIAN,
        ),
        (
            "SELECT * FROM business.customers c JOIN business.orders o USING(id,id)",
            Code.SCOPE,
        ),
        ("SELECT * FROM (SELECT id FROM business.customers)", Code.SCOPE),
        (
            "SELECT id FROM business.customers UNION "
            "SELECT id, status FROM business.orders",
            Code.SCOPE,
        ),
        ("SELECT otherdb.business.customers.id FROM business.customers", Code.SCOPE),
        ("SELECT other.customers.* FROM business.customers", Code.SCOPE),
        ("SELECT *", Code.SCOPE),
        ("SELECT * AS x FROM business.customers", Code.UNSUPPORTED),
        ("SELECT count(customers.*) FROM business.customers", Code.UNSUPPORTED),
        ("SELECT 1 LIMIT 9223372036854775808", Code.LIMIT),
        ('SELECT "ABS"(1)', Code.FUNCTION),
        ("SELECT (SELECT id, name FROM business.customers)", Code.SCOPE),
        ("SELECT id FROM business.customers ORDER BY 2", Code.SCOPE),
        ("SELECT id FROM business.customers GROUP BY 0", Code.SCOPE),
        ("SELECT 1 AS " + "a" * 64, Code.SCOPE),
        ('SELECT 1 AS "a\x00b"', Code.SCOPE),
        ("SELECT 1 AS café", Code.UNSUPPORTED),
        ("SELECT '" + "x" * 32769 + "'", Code.SIZE),
        ("SELECT " + ",".join("1" for _ in range(4096)), Code.SIZE),
    ],
)
def test_additional_boundaries(
    sql: str,
    code: Code,
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
) -> None:
    result = validate(sql, gate_snapshot, gate_policy)
    assert not result.accepted and result.violations[0].code == code


def test_no_candidate_logs(
    caplog: pytest.LogCaptureFixture, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    assert not validate(
        "CALL fixture_secret_marker()", gate_snapshot, gate_policy
    ).accepted
    assert "fixture_secret_marker" not in caplog.text


def test_policy_tightens_canonical_functions(
    gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    for name, sql in (
        ("date_trunc", "SELECT date_trunc('month', current_date)"),
        ("length", "SELECT char_length('a')"),
        ("abs", "SELECT pg_catalog.abs(1)"),
    ):
        policy = gate_policy.model_copy(
            update={"blocked_functions": (*gate_policy.blocked_functions, name)}
        )
        assert validate(sql, gate_snapshot, policy).violations[0].code == Code.FUNCTION
    invalid = gate_policy.model_copy(update={"max_limit": 1000})
    assert (
        validate("SELECT 1", gate_snapshot, invalid).violations[0].code == Code.POLICY
    )


def test_version_and_final_reparse_fail_closed(
    monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot, gate_policy: GatePolicy
) -> None:
    from text2sql.gate import parser

    original = parser.parse
    for change in ("depth", "limit"):
        calls = 0

        def altered(sql: str, change: str = change) -> sqlglot.exp.Expr:
            nonlocal calls
            calls += 1
            tree = original(sql)
            if calls == 2:
                if change == "depth":
                    return original("SELECT (SELECT 1)")
                tree.set(
                    "limit", sqlglot.exp.Limit(expression=sqlglot.exp.Literal.number(1))
                )
            return tree

        monkeypatch.setattr(parser, "parse", altered)
        result = validate("SELECT 1", gate_snapshot, gate_policy)
        assert not result.accepted and result.violations[0].code == Code.INTERNAL
    monkeypatch.setattr(parser, "parse", original)
    monkeypatch.setattr(parser, "INSTALLED_VERSION", "unverified")
    assert (
        validate("SELECT 1", gate_snapshot, gate_policy).violations[0].code
        == Code.INTERNAL
    )
