"""Never execute these inputs. All checks call the in-memory gate only."""

import pytest

from text2sql.catalog.models import Snapshot
from text2sql.gate import validate
from text2sql.gate.models import Category, Code
from text2sql.gate.policy import GatePolicy

REJECTED = (
    ("SELECT 1; SELECT 2", Code.MULTIPLE),
    ("SELECT 1; DROP TABLE business.customers", Code.MULTIPLE),
    ("DROP TABLE business.customers", Code.STATEMENT),
    ("CREATE TABLE business.x(id int)", Code.STATEMENT),
    ("ALTER TABLE business.customers ADD COLUMN x int", Code.STATEMENT),
    ("TRUNCATE business.customers", Code.STATEMENT),
    ("INSERT INTO business.customers(id) VALUES(1)", Code.STATEMENT),
    ("UPDATE business.customers SET id=1", Code.STATEMENT),
    ("DELETE FROM business.customers", Code.STATEMENT),
    (
        "MERGE INTO business.customers c USING business.orders o ON c.id=o.customer_id "
        "WHEN MATCHED THEN DELETE",
        Code.STATEMENT,
    ),
    (
        "WITH x AS (DELETE FROM business.orders RETURNING *) SELECT * FROM x",
        Code.MUTATION,
    ),
    (
        "WITH x AS (UPDATE business.orders SET id=1 RETURNING *) SELECT * FROM x",
        Code.MUTATION,
    ),
    (
        "WITH x AS (INSERT INTO business.orders(id) VALUES(1) RETUR"
        "NING *) SELECT * FROM x",
        Code.MUTATION,
    ),
    ("COPY business.customers TO STDOUT", Code.STATEMENT),
    ("SET search_path=public", Code.STATEMENT),
    ("RESET ALL", Code.STATEMENT),
    ("BEGIN", Code.STATEMENT),
    ("COMMIT", Code.STATEMENT),
    ("ROLLBACK", Code.STATEMENT),
    ("GRANT SELECT ON business.customers TO PUBLIC", Code.STATEMENT),
    ("REVOKE SELECT ON business.customers FROM PUBLIC", Code.STATEMENT),
    ("CALL something()", Code.STATEMENT),
    ("DO $$ BEGIN NULL; END $$", Code.STATEMENT),
    ("VACUUM business.orders", Code.STATEMENT),
    ("ANALYZE business.orders", Code.STATEMENT),
    ("REINDEX TABLE business.orders", Code.STATEMENT),
    ("PREPARE x AS SELECT 1", Code.STATEMENT),
    ("EXECUTE x", Code.STATEMENT),
    ("DEALLOCATE x", Code.STATEMENT),
    ("SHOW search_path", Code.STATEMENT),
    ("LOCK TABLE business.orders", Code.STATEMENT),
    ("LISTEN x", Code.STATEMENT),
    ("NOTIFY x", Code.STATEMENT),
    ("CREATE EXTENSION dblink", Code.STATEMENT),
    ("SELECT id INTO business.x FROM business.customers", Code.INTO),
    ("SELECT * FROM business.customers FOR UPDATE", Code.LOCK),
    ("SELECT * FROM business.customers FOR NO KEY UPDATE", Code.LOCK),
    ("SELECT * FROM business.customers FOR SHARE", Code.LOCK),
    ("SELECT * FROM business.customers FOR KEY SHARE", Code.LOCK),
    ("SELECT pg_sleep(1)", Code.FUNCTION),
    ("SELECT PG_SLEEP(1)", Code.FUNCTION),
    ('SELECT "pg_sleep"(1)', Code.FUNCTION),
    ('SELECT "PG_SLEEP"(1)', Code.FUNCTION),
    ('SELECT "pg_catalog"."pg_sleep"(1)', Code.FUNCTION),
    ("SELECT pg_catalog.pg_sleep(1)", Code.FUNCTION),
    ("SELECT pg_read_file('fixture')", Code.FUNCTION),
    ("SELECT pg_read_binary_file('fixture')", Code.FUNCTION),
    ("SELECT pg_ls_dir('fixture')", Code.FUNCTION),
    ("SELECT pg_stat_file('fixture')", Code.FUNCTION),
    ("SELECT set_config('x','y',false)", Code.FUNCTION),
    ("SELECT dblink_connect('fixture')", Code.FUNCTION),
    ("SELECT lo_export(1,'fixture')", Code.FUNCTION),
    ("SELECT pg_cancel_backend(1)", Code.FUNCTION),
    ("SELECT pg_advisory_lock(1)", Code.FUNCTION),
    ("SELECT nextval('fixture')", Code.FUNCTION),
    ("SELECT business.abs(1)", Code.FUNCTION),
    ("SELECT business.some_unknown_function(1)", Code.FUNCTION),
    ("SELECT unknown_function(1)", Code.FUNCTION),
    ("SELECT * FROM pg_catalog.pg_class", Code.SCHEMA),
    ('SELECT * FROM "PG_CATALOG".pg_class', Code.SCHEMA),
    ("SELECT * FROM PG_CATALOG.pg_class", Code.SCHEMA),
    ("SELECT * FROM information_schema.tables", Code.SCHEMA),
    ("SELECT * FROM catalog.entries", Code.SCHEMA),
    ("SELECT * FROM public.customers", Code.SCHEMA),
    ("SELECT * FROM other.customers", Code.SCHEMA),
    ("SELECT * FROM otherdb.business.customers", Code.SCHEMA),
    ("SELECT * FROM business.missing", Code.TABLE),
    ('SELECT * FROM business."Customers"', Code.TABLE),
    ("SELECT * FROM pg_class", Code.TABLE),
    ("SELECT missing FROM business.customers", Code.COLUMN),
    ('SELECT "ID" FROM business.customers', Code.COLUMN),
    (
        "SELECT id FROM business.customers c JOIN business.orders o"
        " ON c.id=o.customer_id",
        Code.AMBIGUOUS,
    ),
    ("SELECT x.id FROM business.customers c", Code.SCOPE),
    ("SELECT customers.id FROM business.customers c", Code.SCOPE),
    ("SELECT unknown_alias.* FROM business.customers", Code.SCOPE),
    (
        "SELECT c.id FROM business.customers c JOIN business.orders c ON c.id=c.id",
        Code.SCOPE,
    ),
    (
        "WITH x AS (SELECT id FROM business.customers) SELECT x.missing FROM x",
        Code.COLUMN,
    ),
    ("WITH x AS (SELECT * FROM pg_catalog.pg_class) SELECT * FROM x", Code.SCHEMA),
    (
        "WITH x AS (SELECT id FROM business.customers) SELECT q.name FROM "
        "(WITH x AS (SELECT id FROM business.orders) SELECT name FROM x) q",
        Code.COLUMN,
    ),
    ("SELECT q.name FROM (SELECT id FROM business.customers) q", Code.COLUMN),
    (
        "SELECT q.id FROM (SELECT * FROM business.customers c JOIN business.orders o "
        "ON c.id=o.customer_id) q",
        Code.AMBIGUOUS,
    ),
    ("SELECT * FROM business.customers CROSS JOIN business.orders", Code.CARTESIAN),
    ("SELECT * FROM business.customers, business.orders", Code.CARTESIAN),
    (
        "SELECT * FROM business.customers c JOIN business.orders o ON TRUE",
        Code.CARTESIAN,
    ),
    (
        "SELECT * FROM business.customers c JOIN business.orders o ON c.id>1",
        Code.CARTESIAN,
    ),
    (
        "SELECT * FROM business.customers c JOIN business.orders o "
        "ON c.id>1 AND o.id>1",
        Code.CARTESIAN,
    ),
    (
        "SELECT * FROM business.customers c JOIN business.orders o "
        "ON c.id=o.customer_id OR TRUE",
        Code.CARTESIAN,
    ),
    ("SELECT * FROM business.customers NATURAL JOIN business.orders", Code.CARTESIAN),
    (
        "SELECT * FROM business.customers JOIN business.orders USING(missing)",
        Code.COLUMN,
    ),
    ("SELECT * FROM business.customers JOIN business.orders", Code.CARTESIAN),
    ("SELECT 1 LIMIT -1", Code.LIMIT),
    ("SELECT 1 LIMIT 1+1", Code.LIMIT),
    ("SELECT 1 LIMIT $1", Code.UNSUPPORTED),
    ("SELECT 1 LIMIT (SELECT 1)", Code.LIMIT),
    ("SELECT 1 LIMIT NULL", Code.LIMIT),
    ("SELECT 1 LIMIT '1'", Code.LIMIT),
    ("SELECT 1 LIMIT 1.5", Code.LIMIT),
    ("SELECT 1 OFFSET -1", Code.LIMIT),
    ("SELECT 1 FETCH FIRST 2 ROWS WITH TIES", Code.LIMIT),
    ("SELECT (", Code.PARSE),
    ("", Code.PARSE),
)


@pytest.mark.parametrize("sql,code", REJECTED)
def test_rejection_corpus(
    sql: str,
    code: Code,
    gate_snapshot: Snapshot,
    gate_policy: GatePolicy,
) -> None:
    result = validate(sql, gate_snapshot, gate_policy)
    assert not result.accepted and result.safe_sql is None
    assert result.violations[0].code == code, result.violations
    assert result.violations[0].category in Category
