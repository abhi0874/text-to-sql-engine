"""Explicit, non-destructive initialization of an empty deployment database.

Accepts only a locally produced business/catalog pg_dump with INSERT statements.
No remote action occurs at import. Credentials come only from environment variables.
"""

import argparse
import json
import os
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from text2sql.audit.setup import initialize as initialize_audit
from text2sql.catalog.introspection import introspect
from text2sql.online.runtime import SCHEMA
from text2sql.seed.dataset import Dataset, fingerprint, tables

DATASET = "a40726e8ca53663ee4b4392cdc8c512a62f19d51c418027240b7353fc73eb9b3"
ROOT = Path(__file__).resolve().parents[1]


def inspect(conn: psycopg.Connection[Any]) -> dict[str, object]:
    snapshot = introspect(conn, ("business",))
    data: Dataset = {}
    for table in tables():
        data[table.name] = conn.execute(
            sql.SQL("SELECT {} FROM business.{} ORDER BY id").format(
                sql.SQL(",").join(map(sql.Identifier, table.columns)),
                sql.Identifier(table.name),
            )
        ).fetchall()
    if snapshot.fingerprint != SCHEMA or fingerprint(data) != DATASET:
        raise ValueError("Frozen database identity mismatch")
    catalog = conn.execute(
        "SELECT count(*),min(dimension),max(dimension) FROM catalog.entries"
    ).fetchone()
    if catalog != (322, 384, 384):
        raise ValueError("Approved real catalog required")
    provenance = conn.execute(
        "SELECT DISTINCT provenance FROM catalog.entries"
    ).fetchall()
    if len(provenance) != 1:
        raise ValueError("Mixed catalog provenance")
    embedding = json.loads(json.loads(provenance[0][0])["embedding"])
    approved = {
        "provider": "sentence-transformers",
        "model": "sentence-transformers/all-MiniLM-L6-v2",
        "revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "dimension": 384,
        "normalization": True,
        "device": "cpu",
    }
    if any(embedding.get(key) != value for key, value in approved.items()):
        raise ValueError("Approved embedding provenance required")
    if conn.execute(
        "SELECT schema_fingerprint FROM catalog.state WHERE singleton"
    ).fetchone() != (SCHEMA,):
        raise ValueError("Catalog schema identity mismatch")
    version = conn.execute(
        "SELECT extversion FROM pg_extension WHERE extname='vector'"
    ).fetchone()
    size = conn.execute("SELECT pg_database_size(current_database())").fetchone()
    assert version is not None and size is not None
    return {
        "schema_fingerprint": snapshot.fingerprint,
        "dataset_fingerprint": fingerprint(data),
        "tables": len(data),
        "rows": sum(map(len, data.values())),
        "catalog_entries": catalog[0],
        "embedding_dimension": catalog[1],
        "embedding_provenance": embedding,
        "pgvector_version": version[0],
        "database_bytes": size[0],
    }


def initialize(
    conn: psycopg.Connection[Any], dump: str, app_password: str, query_password: str
) -> dict[str, object]:
    """One transaction; refuse existing roles or application schemas."""
    if conn.info.dbname != "text2sql_local":
        raise ValueError("Database name is part of the frozen schema identity")
    if not app_password or not query_password or app_password == query_password:
        raise ValueError("Separate nonempty runtime credentials required")
    if (
        conn.execute(
            "SELECT FROM pg_namespace WHERE nspname IN "
            "('business','catalog','audit','online')"
        ).fetchone()
        is not None
    ):
        raise ValueError("Refusing a nonempty deployment target")
    if (
        conn.execute(
            "SELECT FROM pg_roles WHERE rolname IN ('text2sql_app','text2sql_query')"
        ).fetchone()
        is not None
    ):
        raise ValueError("Refusing to modify existing runtime roles")
    # Accept pg_dump restrict markers only; reject other psql commands.
    statements = []
    for line in dump.splitlines():
        if line.startswith(("\\restrict ", "\\unrestrict ")):
            continue
        if line.startswith("\\") or line.startswith("COPY "):
            raise ValueError("Use pg_dump --inserts, no psql commands")
        statements.append(line)
    for role, password in (
        ("text2sql_app", app_password),
        ("text2sql_query", query_password),
    ):
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOINHERIT PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
    conn.execute("ALTER ROLE text2sql_query SET default_transaction_read_only=on")
    conn.execute("REVOKE ALL ON DATABASE text2sql_local FROM PUBLIC")
    conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
    conn.execute(
        "GRANT CONNECT ON DATABASE text2sql_local TO text2sql_app,text2sql_query"
    )
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    conn.execute("\n".join(statements), prepare=False)
    conn.execute("REVOKE ALL ON SCHEMA business,catalog FROM PUBLIC")
    conn.execute("GRANT USAGE ON SCHEMA business TO text2sql_query")
    conn.execute("GRANT SELECT ON ALL TABLES IN SCHEMA business TO text2sql_query")
    conn.execute("GRANT USAGE ON SCHEMA catalog,public TO text2sql_app")
    conn.execute(
        "GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA catalog "
        "TO text2sql_app"
    )
    initialize_audit(conn, "text2sql_app", "text2sql_query")
    conn.execute((ROOT / "deploy/online/quota.sql").read_text())
    result = inspect(conn)
    for role in ("text2sql_app", "text2sql_query"):
        verify_role(conn, role)
    return result


def verify_role(conn: psycopg.Connection[Any], role: str) -> None:
    if conn.execute(
        "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication "
        "OR rolbypassrls OR EXISTS(SELECT FROM pg_auth_members WHERE member=r.oid) "
        "FROM pg_roles r WHERE rolname=%s",
        (role,),
    ).fetchone() != (False,):
        raise ValueError("Unsafe role attributes/membership")
    if conn.execute(
        "SELECT has_database_privilege(%s,current_database(),'CREATE') OR "
        "has_database_privilege(%s,current_database(),'TEMP')",
        (role, role),
    ).fetchone() != (False,):
        raise ValueError("Unexpected database creation privileges")
    for name in ("business", "catalog", "audit", "online", "public"):
        if conn.execute(
            "SELECT has_schema_privilege(%s,%s,'CREATE')", (role, name)
        ).fetchone() != (False,):
            raise ValueError("Unexpected schema creation privileges")
    for table in tables():
        name = "business." + table.name
        for privilege in (
            "SELECT",
            "INSERT",
            "UPDATE",
            "DELETE",
            "TRUNCATE",
            "TRIGGER",
        ):
            expected = role == "text2sql_query" and privilege == "SELECT"
            if conn.execute(
                "SELECT has_table_privilege(%s,%s,%s)", (role, name, privilege)
            ).fetchone() != (expected,):
                raise ValueError("Unsafe business grants")
    for name in ("audit.requests", "online.usage", "online.slot", "online.tokens"):
        for privilege in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            expected = role == "text2sql_app" and privilege in (
                "SELECT",
                "INSERT",
                "UPDATE",
            )
            if conn.execute(
                "SELECT has_table_privilege(%s,%s,%s)", (role, name, privilege)
            ).fetchone() != (expected,):
                raise ValueError("Unsafe metadata grants")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump", type=Path)
    parser.add_argument("--initialize-empty", action="store_true")
    args = parser.parse_args()
    try:
        url = os.environ["NEON_BOOTSTRAP_DATABASE_URL"]
        info = conninfo_to_dict(url)
        host = str(info.get("host", ""))
        if (
            not host.endswith(".neon.tech")
            or "-pooler." in host
            or info.get("sslmode") != "verify-full"
            or info.get("dbname") != "text2sql_local"
        ):
            raise ValueError("Direct verified TLS Neon target required")
        with psycopg.connect(url, connect_timeout=10) as conn:
            if args.initialize_empty:
                if args.dump is None:
                    raise ValueError("Trusted local dump required")
                result = initialize(
                    conn,
                    args.dump.read_text(),
                    os.environ["ONLINE_APP_PASSWORD"],
                    os.environ["ONLINE_QUERY_PASSWORD"],
                )
            else:
                result = inspect(conn)
                for role in ("text2sql_app", "text2sql_query"):
                    verify_role(conn, role)
        print(json.dumps(result, indent=2))
    except Exception:
        # PostgreSQL DDL errors can echo passwords: never print raw exceptions.
        raise SystemExit(
            "Neon preparation failed; no credential details displayed."
        ) from None


if __name__ == "__main__":
    main()
