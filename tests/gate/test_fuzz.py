"""Structured security-boundary properties; acceptance profile = 500 each."""

from hypothesis import given
from hypothesis import strategies as st
from sqlglot import exp, parse_one

from text2sql.catalog.models import Snapshot
from text2sql.gate import validate
from text2sql.gate.models import Code
from text2sql.gate.policy import GatePolicy

SPACE = st.sampled_from([" ", "\n", "\t", " /* ; */ ", " -- ;\n"])
ALIAS = st.from_regex(r"[a-z][a-z0-9]{0,10}", fullmatch=True).map(
    lambda x: "alias_" + x
)


@given(
    space=SPACE,
    upper=st.booleans(),
    nonce=st.integers(0, 1000000),
    mutation=st.sampled_from(
        [
            "DROP TABLE business.orders",
            "DELETE FROM business.orders",
            "UPDATE business.orders SET id=1",
            "CREATE TABLE business.x(id int)",
            "SET search_path=public",
        ]
    ),
)
def test_statement_formatting(
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    space: str,
    upper: bool,
    mutation: str,
    nonce: int,
) -> None:
    text = mutation if upper else mutation.lower()
    text += f" /* {nonce} */"
    text = text.replace(" ", space)
    for sql in (text, "SELECT 'literal;not_statement'" + space + ";" + space + text):
        result = validate(sql, gate_snapshot, gate_policy)
        assert not result.accepted and result.violations


@given(
    name=st.sampled_from(
        [
            "pg_sleep",
            "pg_sleep_for",
            "pg_sleep_until",
            "pg_read_file",
            "set_config",
            "dblink_connect",
            "lo_export",
            "pg_advisory_lock",
            "pg_terminate_backend",
            "nextval",
        ]
    ),
    casing=st.sampled_from(["lower", "upper", "mixed"]),
    quoted=st.booleans(),
    schema=st.sampled_from(["", "pg_catalog.", '"pg_catalog".', "business."]),
    space=SPACE,
    nesting=st.integers(0, 4),
)
def test_dangerous_function_normalization(
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    name: str,
    casing: str,
    quoted: bool,
    schema: str,
    space: str,
    nesting: int,
) -> None:
    if casing == "upper":
        name = name.upper()
    elif casing == "mixed":
        name = "".join(c.upper() if i % 2 else c for i, c in enumerate(name))
    if quoted:
        name = '"' + name + '"'
    call = schema + name + space + "(1)"
    for _ in range(nesting):
        call = "coalesce(" + call + ", 0)"
    result = validate("SELECT " + call, gate_snapshot, gate_policy)
    assert not result.accepted and result.violations[0].code == Code.FUNCTION


@given(alias=ALIAS, quoted=st.booleans(), scenario=st.integers(0, 3))
def test_scope_aliases(
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    alias: str,
    quoted: bool,
    scenario: int,
) -> None:
    if quoted:
        alias = '"' + alias.upper() + '"'
    sql = [
        f"SELECT {alias}.absent FROM business.customers {alias}",
        f"SELECT id FROM business.customers {alias} JOIN business.orders other "
        f"ON {alias}.id=other.customer_id",
        f"WITH {alias} AS (SELECT id FROM business.customers) "
        f"SELECT absent FROM {alias}",
        f"SELECT {alias}.id FROM business.absent {alias}",
    ][scenario]
    result = validate(sql, gate_snapshot, gate_policy)
    assert not result.accepted
    assert result.violations[0].code in {Code.COLUMN, Code.AMBIGUOUS, Code.TABLE}


@given(
    value=st.integers(min_value=-1000, max_value=10**12),
    offset=st.integers(0, 10000),
    form=st.sampled_from(["limit", "fetch", "missing", "all"]),
)
def test_limit_invariant(
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    value: int,
    offset: int,
    form: str,
) -> None:
    clause = {
        "limit": f"LIMIT {value}",
        "fetch": f"FETCH FIRST {value} ROWS ONLY",
        "missing": "",
        "all": "LIMIT ALL",
    }[form]
    sql = f"SELECT id FROM business.customers OFFSET {offset} {clause}"
    result = validate(sql, gate_snapshot, gate_policy)
    if value < 0 and form in {"limit", "fetch"}:
        assert not result.accepted
    else:
        assert result.accepted and result.safe_sql
        final = parse_one(result.safe_sql, read="postgres")
        limit = final.args["limit"].expression
        assert isinstance(limit, exp.Literal) and 0 <= int(limit.this) <= 100
        expected = min(value, 100) if form in {"limit", "fetch"} else 100
        assert result.effective_limit == expected
        assert final.args["offset"].expression.this == str(offset)


@given(
    kind=st.sampled_from(["DELETE", "UPDATE", "INSERT", "DROP", "CREATE"]),
    wrapped=st.booleans(),
    alias=ALIAS,
    ident=st.integers(1, 10000),
)
def test_mutation_ast_invariant(
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    kind: str,
    wrapped: bool,
    alias: str,
    ident: int,
) -> None:
    sql = {
        "DELETE": f"DELETE FROM business.orders WHERE id={ident} RETURNING id",
        "UPDATE": f"UPDATE business.orders SET id={ident} RETURNING id",
        "INSERT": f"INSERT INTO business.orders(id) VALUES({ident}) RETURNING id",
        "DROP": "DROP TABLE business.orders",
        "CREATE": f"CREATE TABLE business.{alias}(id int)",
    }[kind]
    mutation = parse_one(sql, read="postgres")
    tree: exp.Expr
    if wrapped:
        tree = exp.select("*").from_(alias).with_(alias, as_=mutation)
    else:
        tree = mutation
    assert any(isinstance(n, (exp.DDL, exp.DML, exp.Drop)) for n in tree.walk())
    result = validate(tree.sql(dialect="postgres"), gate_snapshot, gate_policy)
    assert not result.accepted and result.safe_sql is None


@given(fragment=st.text(max_size=200), space=SPACE)
def test_malformed_parser_failures(
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
    fragment: str,
    space: str,
) -> None:
    # Arbitrary tokenization input inside an escaped literal plus an incomplete
    # FROM subquery; fragments cannot balance or comment out the required failure.
    literal = "'" + fragment.replace("'", "''") + "'"
    result = validate(
        "SELECT " + space + literal + " FROM (", gate_snapshot, gate_policy
    )
    assert not result.accepted and result.violations and result.safe_sql is None
