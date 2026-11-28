"""Fixed supported-valid analytical SQL, checked against real PostgreSQL."""

VALID_SQL = (
    "SELECT id FROM business.customers",
    "SELECT c.id, c.name FROM business.customers AS c ORDER BY c.id",
    "SELECT id FROM customers LIMIT 10",
    'SELECT "c"."id" FROM "business"."customers" AS "c"',
    "SELECT ID FROM BUSINESS.CUSTOMERS LIMIT 1000",
    "SELECT * FROM business.regions LIMIT 0",
    "SELECT c.* FROM business.customers c OFFSET 2",
    "SELECT DISTINCT status FROM business.orders ORDER BY status",
    "SELECT customer_id, count(*) AS n FROM business.orders GROUP BY customer_id "
    "HAVING count(*) > 0 ORDER BY n DESC",
    "SELECT sum(amount) AS total, avg(amount) AS average, min(amount) AS low, "
    "max(amount) AS high FROM business.invoices",
    "SELECT c.id, o.id AS order_id FROM business.customers c JOIN business.orders o "
    "ON c.id=o.customer_id",
    "SELECT c.name, sum(i.quantity*i.price) AS total FROM business.customers c "
    "JOIN business.orders o ON o.customer_id=c.id JOIN business.order_items i "
    "ON i.order_id=o.id GROUP BY c.name ORDER BY total DESC",
    "SELECT c.id, o.id AS order_id FROM business.customers c LEFT JOIN "
    "business.orders o ON c.id=o.customer_id AND o.status='open'",
    "SELECT id, c.name, o.status FROM business.customers c "
    "JOIN business.orders o USING(id)",
    "SELECT * FROM business.customers c FULL JOIN business.orders o USING(id)",
    "WITH recent AS (SELECT customer_id, id AS order_id FROM business.orders) "
    "SELECT customer_id, order_id FROM recent",
    "WITH recent(customer, order_number) AS (SELECT customer_id"
    ", id FROM business.orders) "
    "SELECT customer, order_number FROM recent",
    "WITH a AS (SELECT id FROM business.customers), b AS (SELEC"
    "T id AS customer FROM a) "
    "SELECT customer FROM b",
    "WITH orders AS (SELECT id FROM business.customers) SELECT id FROM orders",
    "WITH x AS (SELECT id FROM business.customers) SELECT q.id FROM "
    "(WITH x AS (SELECT id FROM business.orders) SELECT id FROM x) q",
    "SELECT q.customer, q.n FROM (SELECT customer_id AS customer, count(*) AS n "
    "FROM business.orders GROUP BY customer_id) q",
    "SELECT q.id FROM (SELECT r.id FROM (SELECT id FROM business.customers) r) q",
    "SELECT c.id, (SELECT max(o.id) FROM business.orders o WHERE o.customer_id=c.id) "
    "AS last_order FROM business.customers c",
    "SELECT c.id FROM business.customers c WHERE EXISTS "
    "(SELECT 1 FROM business.orders o WHERE o.customer_id=c.id)",
    "SELECT id FROM business.customers WHERE id IN "
    "(SELECT customer_id FROM business.orders)",
    "SELECT id, row_number() OVER (PARTITION BY status ORDER BY id) AS rn "
    "FROM business.orders",
    "SELECT id, rank() OVER (ORDER BY amount) AS r, dense_rank("
    ") OVER (ORDER BY amount) "
    "AS dr FROM business.invoices",
    "SELECT id, lag(amount) OVER (ORDER BY id) AS previous, lead(amount) OVER "
    "(ORDER BY id) AS next FROM business.invoices",
    "SELECT id, sum(amount) OVER (ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING "
    "AND CURRENT ROW) AS running FROM business.invoices",
    "SELECT CASE WHEN amount > 500 THEN 'large' ELSE 'small' END AS size "
    "FROM business.invoices",
    "SELECT coalesce(nullif(status, 'open'), 'other') AS label FROM business.orders",
    "SELECT lower(name) AS small, upper(name) AS big, length(name) AS chars "
    "FROM business.customers",
    "SELECT round(avg(amount), 2) AS average, abs(min(amount)) AS minimum "
    "FROM business.invoices",
    "SELECT date_trunc('month', event_date) AS month, extract(year FROM event_date) "
    "AS year FROM business.orders",
    "SELECT id FROM business.customers UNION SELECT customer_id FROM business.orders",
    "SELECT id FROM business.customers INTERSECT SELECT custome"
    "r_id FROM business.orders",
    "SELECT id FROM business.customers EXCEPT SELECT customer_id FROM business.orders",
    "SELECT id AS key FROM business.customers UNION ALL SELECT customer_id "
    "FROM business.orders ORDER BY key LIMIT 15",
    "SELECT q.id FROM (SELECT id FROM business.customers UNION SELECT customer_id "
    "FROM business.orders) q",
    "SELECT status AS state, count(*) AS n FROM business.orders"
    " GROUP BY state ORDER BY n",
    "SELECT id, name FROM business.customers ORDER BY 1 LIMIT ALL OFFSET 1",
    "SELECT id FROM business.customers ORDER BY id FETCH FIRST 4 ROWS ONLY",
    "SELECT id FROM business.customers FETCH FIRST ROW ONLY",
    "SELECT 'a;b' AS text; -- trailing ; comment\n",
    "SELECT pg_catalog.abs(-5) AS value",
    "SELECT count(*) FILTER (WHERE status='open') AS open_orders FROM business.orders",
    "SELECT id::text AS label FROM business.customers",
    "SELECT q.k FROM (SELECT id FROM business.customers) AS q(k)",
)
