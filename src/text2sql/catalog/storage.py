"""Bootstrap-owned catalog DDL; application gets DML, never DDL/ownership."""

from typing import Any

import psycopg
from psycopg import sql


def initialize(conn: psycopg.Connection[Any], app_role: str, query_role: str) -> None:
    conn.execute("CREATE SCHEMA IF NOT EXISTS catalog")
    conn.execute("""CREATE TABLE IF NOT EXISTS catalog.entries (
        identity text PRIMARY KEY,
        kind text NOT NULL CHECK (kind IN ('table','column')),
        fingerprint text NOT NULL,
        description text NOT NULL CHECK (length(description)>0),
        provenance text NOT NULL,
        dimension integer NOT NULL CHECK (dimension BETWEEN 1 AND 16000),
        embedding public.vector NOT NULL,
        refreshed_at timestamptz NOT NULL DEFAULT transaction_timestamp(),
        CHECK (public.vector_dims(embedding)=dimension)
    )""")
    conn.execute("""CREATE TABLE IF NOT EXISTS catalog.state (
        singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
        schema_fingerprint text NOT NULL,
        refreshed_at timestamptz NOT NULL DEFAULT transaction_timestamp()
    )""")
    conn.execute("TRUNCATE catalog.entries, catalog.state")
    for role in ("PUBLIC", query_role, app_role):
        who = sql.SQL("PUBLIC") if role == "PUBLIC" else sql.Identifier(role)
        conn.execute(sql.SQL("REVOKE ALL ON SCHEMA catalog FROM {}").format(who))
        conn.execute(
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA catalog FROM {}").format(who)
        )
    conn.execute(
        sql.SQL("GRANT USAGE ON SCHEMA catalog, public TO {}").format(
            sql.Identifier(app_role)
        )
    )
    conn.execute(
        sql.SQL(
            "GRANT SELECT, INSERT, UPDATE, DELETE "
            "ON catalog.entries, catalog.state TO {}"
        ).format(sql.Identifier(app_role))
    )
