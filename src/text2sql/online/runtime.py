"""Full-schema online adapter using the existing audit-first safe pipeline."""

from collections.abc import Callable
from uuid import UUID

from text2sql.api.runtime import Runtime
from text2sql.audit.repository import application_connection
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Snapshot
from text2sql.evaluation.harness import full_schema
from text2sql.llm.client import LLMClient, LLMError, Request, Response
from text2sql.online.quota import Quota
from text2sql.pruning.models import PrunedSchema

SCHEMA = "e19b0da7db83c46d069ef5fdd00eb90628a1345a89887032d6d9d589e6bebff9"


def check_snapshot(snapshot: Snapshot) -> None:
    if snapshot.fingerprint != SCHEMA or len(snapshot.tables) != 67:
        raise RuntimeError("Online schema identity differs from approved fixture")


class BudgetClient:
    def __init__(self, delegate: LLMClient, quota: Quota, owner: UUID) -> None:
        self.delegate, self.quota, self.owner = delegate, quota, owner

    def complete(self, request: Request) -> Response:
        try:
            self.quota.attempt(self.owner)
        except Exception:
            raise LLMError("global_budget_unavailable") from None
        return self.delegate.complete(request)


class FullRuntime(Runtime):
    def prune(self, question: str) -> PrunedSchema:
        with application_connection(self.settings) as conn:
            snapshot = introspect(conn, ("business",))
            check_snapshot(snapshot)
        return full_schema(question, snapshot)

    def ready(self) -> None:
        with application_connection(self.settings) as conn:
            snapshot = introspect(conn, ("business",))
            check_snapshot(snapshot)
            conn.execute("SELECT request_id FROM audit.requests LIMIT 0")
            conn.execute("SELECT owner FROM online.slot WHERE singleton")
            if conn.execute("SELECT count(*) FROM catalog.entries").fetchone() != (
                322,
            ):
                raise RuntimeError("Incomplete catalog")
            if conn.execute(
                "SELECT schema_fingerprint FROM catalog.state WHERE singleton"
            ).fetchone() != (SCHEMA,):
                raise RuntimeError("Catalog identity mismatch")
            if conn.execute(
                "SELECT has_table_privilege(current_user,'audit.requests','INSERT') "
                "AND has_table_privilege(current_user,'audit.requests','UPDATE') "
                "AND NOT has_table_privilege(current_user,'audit.requests','DELETE')"
            ).fetchone() != (True,):
                raise RuntimeError("Unsafe audit grants")
            roles = conn.execute(
                "SELECT rolname FROM pg_roles WHERE rolname IN "
                "('text2sql_app','text2sql_query') AND NOT "
                "(rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication "
                "OR rolbypassrls) AND NOT EXISTS "
                "(SELECT FROM pg_auth_members WHERE member=pg_roles.oid)"
            ).fetchall()
            if len(roles) != 2:
                raise RuntimeError("Unsafe runtime roles")
        with self.executor(snapshot) as executor:
            executor.check_ready()


def budget_factory(
    factory: Callable[[], LLMClient], quota: Quota, owner: UUID
) -> Callable[[], LLMClient]:
    return lambda: BudgetClient(factory(), quota, owner)
