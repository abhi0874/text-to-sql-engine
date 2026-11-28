"""Lazy request-scoped composition: no network/model/pool construction on import."""

from collections.abc import Callable
from pathlib import Path
from threading import Lock

from pgvector.psycopg import register_vector

from text2sql.api.models import (
    ApiSettings,
    SchemaResponse,
    SchemaTable,
    SearchResponse,
    SearchResult,
)
from text2sql.audit.repository import AuditRepository, application_connection
from text2sql.catalog.embeddings import Embedder, make_embedder, validate_vectors
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Snapshot, canonical
from text2sql.config import Settings
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.generation.models import GenerationRequest
from text2sql.llm.client import LLMClient, LLMError
from text2sql.llm.gemini import GeminiClient
from text2sql.llm.ollama import OllamaClient
from text2sql.pruning.models import PrunedSchema
from text2sql.pruning.retrieval import prune_connection, table_ranking, validate_catalog
from text2sql.retry import ExecutionGuidedRunner, RunResult


class Runtime:
    def __init__(
        self,
        settings: Settings,
        *,
        configured: ApiSettings | None = None,
        client_factory: Callable[[], LLMClient] | None = None,
        embedder_factory: Callable[[], Embedder] | None = None,
        audit: AuditRepository | None = None,
    ) -> None:
        self.settings = (
            ApiSettings.model_validate(configured.model_dump())
            if configured is not None
            else ApiSettings(database_url=settings.database_url)
        )
        self.client_factory = client_factory or self._real_client
        self.embedder_factory = embedder_factory or (
            lambda: make_embedder(self.settings)
        )
        self.audit = audit or AuditRepository(self.settings)
        self._gemini: GeminiClient | None = None
        self._provider_lock = Lock()

    def _real_client(self) -> LLMClient:
        if self.settings.llm_provider == "gemini":
            with self._provider_lock:
                if self._gemini is None:
                    self._gemini = GeminiClient()
                return self._gemini
        if self.settings.llm_provider != "ollama":
            raise LLMError("configuration")
        return OllamaClient()

    def close(self) -> None:
        with self._provider_lock:
            if self._gemini is not None:
                self._gemini.close()

    def prune(self, question: str) -> PrunedSchema:
        with application_connection(self.settings) as conn:
            return prune_connection(
                conn, question, self.settings, self.embedder_factory()
            )

    def executor(self, snapshot: Snapshot) -> SafeQueryExecutor:
        return SafeQueryExecutor(
            snapshot, Path("policies/gate.yaml"), ExecutionSettings()
        )

    def run(self, request: GenerationRequest) -> RunResult:
        with application_connection(self.settings) as conn:
            snapshot = introspect(conn, ("business",))
        if snapshot.fingerprint != request.pruned_schema.schema_fingerprint:
            raise RuntimeError("Schema changed during request")
        client = self.client_factory()
        try:
            with self.executor(snapshot) as executor:
                return ExecutionGuidedRunner(client, executor).run(request)
        finally:
            if isinstance(client, OllamaClient):
                client.close()

    def schema(self) -> SchemaResponse:
        with application_connection(self.settings) as conn:
            snapshot = introspect(conn, ("business",))
            validate_catalog(conn, snapshot, self.embedder_factory())
            descriptions = dict(
                conn.execute(
                    "SELECT identity,description FROM catalog.entries "
                    "WHERE kind='table'"
                ).fetchall()
            )
        return SchemaResponse(
            schema_fingerprint=snapshot.fingerprint,
            tables=tuple(
                SchemaTable(
                    metadata=t,
                    description=descriptions[canonical([t.schema_name, t.name])],
                )
                for t in sorted(snapshot.tables, key=lambda t: (t.schema_name, t.name))
            ),
        )

    def search(self, question: str, top_k: int) -> SearchResponse:
        embedder = self.embedder_factory()
        with application_connection(self.settings) as conn:
            register_vector(conn)
            snapshot = introspect(conn, ("business",))
            validate_catalog(conn, snapshot, embedder)
            vector = validate_vectors(
                embedder.embed([question]), 1, embedder.dimension
            )[0]
            matches = table_ranking(conn, vector, top_k)
            descriptions = dict(
                conn.execute(
                    "SELECT identity,description FROM catalog.entries "
                    "WHERE kind='table'"
                ).fetchall()
            )
        return SearchResponse(
            results=tuple(
                SearchResult(match=m, description=descriptions[m.table.identity])
                for m in matches
            )
        )

    def ready(self) -> None:
        with application_connection(self.settings) as conn:
            snapshot = introspect(conn, ("business",))
            validate_catalog(conn, snapshot, self.embedder_factory())
            conn.execute("SELECT request_id FROM audit.requests LIMIT 0")
            if conn.execute(
                "SELECT has_table_privilege(current_user,'audit.requests','INSERT'),"
                "has_table_privilege(current_user,'audit.requests','UPDATE')"
            ).fetchone() != (True, True):
                raise RuntimeError("Audit grants unavailable")
        with self.executor(snapshot) as executor:
            executor.check_ready()
