"""Atomic reset of the explicitly named local fixture database only."""

from typing import Self

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from pydantic import SecretStr, model_validator

from text2sql.audit.setup import initialize as initialize_audit
from text2sql.catalog.storage import initialize
from text2sql.config import Settings
from text2sql.seed.dataset import STATUSES, fingerprint, generate, tables

APP_ROLE = "text2sql_app"
QUERY_ROLE = "text2sql_query"
MARKER = "text2sql synthetic fixture v1"


class SetupSettings(Settings):
    bootstrap_database_url: SecretStr
    query_database_url: SecretStr
    data_seed: int = 42
    data_scale: int = 1

    @model_validator(mode="after")
    def safe_target(self) -> Self:
        connections = [
            conninfo_to_dict(url.get_secret_value())
            for url in (
                self.bootstrap_database_url,
                self.database_url,
                self.query_database_url,
            )
        ]
        admin, app, query = connections
        for connection in connections:
            if connection.get("host") not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Setup requires a loopback project database")
            if connection.get("dbname") != "text2sql_local":
                raise ValueError("Setup is restricted to text2sql_local")
            if not connection.get("password"):
                raise ValueError("Explicit credentials are required")
            if any(
                connection.get(key) != admin.get(key)
                for key in ("host", "port", "dbname")
            ):
                raise ValueError("All roles must target the same database")
        if admin.get("user") != "text2sql_local":
            raise ValueError("Expected project bootstrap owner")
        if app.get("user") != APP_ROLE or query.get("user") != QUERY_ROLE:
            raise ValueError("Use the documented application and query role names")
        return self


def reset(settings: SetupSettings) -> dict[str, int | str]:
    dataset = generate(settings.data_seed, settings.data_scale)
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(1782341)")
        marker = conn.execute(
            "SELECT obj_description(oid, 'pg_namespace') "
            "FROM pg_namespace WHERE nspname='business'"
        ).fetchone()
        if marker is not None and marker[0] != MARKER:
            raise ValueError("Refusing to replace an unmarked business schema")
        for role, url in (
            (APP_ROLE, settings.database_url),
            (QUERY_ROLE, settings.query_database_url),
        ):
            exists = conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)
            ).fetchone()
            if not exists:
                conn.execute(
                    sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role))
                )
            memberships = conn.execute(
                "SELECT 1 FROM pg_auth_members WHERE member="
                "(SELECT oid FROM pg_roles WHERE rolname=%s)",
                (role,),
            ).fetchone()
            if memberships:
                raise ValueError("Refusing roles with existing memberships")
            password = conninfo_to_dict(url.get_secret_value())["password"]
            conn.execute(
                sql.SQL(
                    "ALTER ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD {}"
                ).format(sql.Identifier(role), sql.Literal(password))
            )
        conn.execute(
            sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(
                sql.Identifier(QUERY_ROLE)
            )
        )
        conn.execute("REVOKE ALL ON DATABASE text2sql_local FROM PUBLIC")
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        for role in (APP_ROLE, QUERY_ROLE):
            conn.execute(
                sql.SQL("REVOKE ALL ON DATABASE text2sql_local FROM {}").format(
                    sql.Identifier(role)
                )
            )
            conn.execute(
                sql.SQL("GRANT CONNECT ON DATABASE text2sql_local TO {}").format(
                    sql.Identifier(role)
                )
            )
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute("DROP SCHEMA IF EXISTS business CASCADE")
        conn.execute("CREATE SCHEMA business")
        conn.execute(
            sql.SQL("COMMENT ON SCHEMA business IS {}").format(sql.Literal(MARKER))
        )
        conn.execute(
            sql.SQL("GRANT USAGE ON SCHEMA business TO {}").format(
                sql.Identifier(QUERY_ROLE)
            )
        )
        conn.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA business "
                "GRANT SELECT ON TABLES TO {}"
            ).format(sql.Identifier(QUERY_ROLE))
        )
        for table in tables():
            definitions: list[sql.Composable] = [sql.SQL("id integer PRIMARY KEY")]
            for name, parent in table.refs:
                definitions.append(
                    sql.SQL("{} integer NOT NULL REFERENCES business.{}(id)").format(
                        sql.Identifier(name + "_id"), sql.Identifier(parent)
                    )
                )
            for field in table.fields:
                if field in {"name", "code"}:
                    kind = "text NOT NULL UNIQUE"
                elif field.endswith("date"):
                    kind = "date NOT NULL"
                elif field in {"status", "priority"}:
                    values = (
                        "'low','normal','urgent'"
                        if field == "priority"
                        else ",".join(
                            "'" + status + "'"
                            for status in STATUSES.get(
                                table.name, ("active", "pending", "closed")
                            )
                        )
                    )
                    kind = f"text NOT NULL CHECK ({field} IN ({values}))"
                else:
                    kind = (
                        f"numeric(12,2) NOT NULL CHECK ({field} >= 0)"
                        if field not in {"quantity", "rating", "days"}
                        else f"integer NOT NULL CHECK ({field} > 0)"
                    )
                definitions.append(sql.SQL("{} " + kind).format(sql.Identifier(field)))
            if table.name in {
                "employee_skills",
                "product_suppliers",
                "ticket_tag_links",
            }:
                definitions[0] = sql.SQL("id integer NOT NULL UNIQUE")
                definitions.append(
                    sql.SQL("PRIMARY KEY ({})").format(
                        sql.SQL(",").join(
                            sql.Identifier(n + "_id") for n, _ in table.refs
                        )
                    )
                )
            if "end_date" in table.fields:
                definitions.append(sql.SQL("CHECK (end_date >= start_date)"))
            conn.execute(
                sql.SQL("CREATE TABLE business.{} ({})").format(
                    sql.Identifier(table.name), sql.SQL(",").join(definitions)
                )
            )
            conn.execute(
                sql.SQL("COMMENT ON TABLE business.{} IS {}").format(
                    sql.Identifier(table.name),
                    sql.Literal(
                        f"Synthetic enterprise {table.name.replace('_', ' ')}; "
                        f"references: {', '.join(p for _, p in table.refs)}."
                    ),
                )
            )
            for name, _ in table.refs:
                conn.execute(
                    sql.SQL("CREATE INDEX ON business.{} ({})").format(
                        sql.Identifier(table.name), sql.Identifier(name + "_id")
                    )
                )
            with conn.cursor().copy(
                sql.SQL("COPY business.{} ({}) FROM STDIN").format(
                    sql.Identifier(table.name),
                    sql.SQL(",").join(map(sql.Identifier, table.columns)),
                )
            ) as copy:
                for row in dataset[table.name]:
                    copy.write_row(row)
            count = conn.execute(
                sql.SQL("SELECT count(*) FROM business.{}").format(
                    sql.Identifier(table.name)
                )
            ).fetchone()
            if count != (len(dataset[table.name]),):
                raise ValueError("Loaded row count mismatch")
        initialize(conn, APP_ROLE, QUERY_ROLE)
        initialize_audit(conn, APP_ROLE, QUERY_ROLE, clear=True)
        conn.execute("ANALYZE")
    return {
        "tables": len(dataset),
        "rows": sum(map(len, dataset.values())),
        "seed": settings.data_seed,
        "fingerprint": fingerprint(dataset),
    }


def main() -> None:
    import json

    try:
        print(json.dumps(reset(SetupSettings()), sort_keys=True))
    except Exception:
        # Never render bootstrap exceptions: PostgreSQL may echo password DDL.
        raise SystemExit(
            "Database reset failed; check local target/configuration and privileges."
        ) from None


if __name__ == "__main__":
    main()
