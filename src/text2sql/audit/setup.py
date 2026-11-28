"""Bootstrap-owned audit storage, separate from business and catalog data."""

from typing import Any

import psycopg
from psycopg import sql

from text2sql.audit.models import Outcome


def initialize(
    conn: psycopg.Connection[Any],
    app_role: str,
    query_role: str,
    *,
    clear: bool = False,
) -> None:
    conn.execute("CREATE SCHEMA IF NOT EXISTS audit")
    conn.execute(
        sql.SQL("""CREATE TABLE IF NOT EXISTS audit.requests (
        request_id uuid PRIMARY KEY,
        created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        completed_at timestamptz,
        question text NOT NULL CHECK (length(question) BETWEEN 1 AND 4000),
        outcome text NOT NULL CHECK (outcome IN ({})),
        duration_ms double precision,
        details jsonb NOT NULL DEFAULT '{{}}'::jsonb
    )""").format(sql.SQL(",").join(sql.Literal(o.value) for o in Outcome))
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS requests_newest ON audit.requests "
        "(created_at DESC, request_id DESC)"
    )
    if clear:
        conn.execute("TRUNCATE audit.requests")
    for role in ("PUBLIC", query_role, app_role):
        who = sql.SQL("PUBLIC") if role == "PUBLIC" else sql.Identifier(role)
        conn.execute(sql.SQL("REVOKE ALL ON SCHEMA audit FROM {}").format(who))
        conn.execute(
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA audit FROM {}").format(who)
        )
    conn.execute(
        sql.SQL("GRANT USAGE ON SCHEMA audit TO {}").format(sql.Identifier(app_role))
    )
    conn.execute(
        sql.SQL("GRANT SELECT, INSERT, UPDATE ON audit.requests TO {}").format(
            sql.Identifier(app_role)
        )
    )


def main() -> None:
    from text2sql.seed.load import APP_ROLE, QUERY_ROLE, SetupSettings

    try:
        settings = SetupSettings()
        with psycopg.connect(
            settings.bootstrap_database_url.get_secret_value()
        ) as conn:
            initialize(conn, APP_ROLE, QUERY_ROLE)
        print("Audit storage initialized; existing records retained.")
    except Exception:
        raise SystemExit("Audit initialization failed; check local setup.") from None


if __name__ == "__main__":
    main()
