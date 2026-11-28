"""Separate public surface: no audit, schema, administrative or SQL routes."""

import hashlib
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from fastapi import FastAPI
from fastapi import Request as HTTPRequest
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import Field
from starlette.middleware.cors import CORSMiddleware

from text2sql.api.errors import ApiError
from text2sql.api.middleware import BodyLimit
from text2sql.api.models import ApiSettings, QueryRequest
from text2sql.api.service import query
from text2sql.catalog.models import Snapshot
from text2sql.config import Settings
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.llm.gemini import GeminiClient, GeminiSettings
from text2sql.online.boundary import Boundary
from text2sql.online.quota import Limited, Quota
from text2sql.online.runtime import FullRuntime, budget_factory
from text2sql.online.security import (
    OnlineSettings,
    peer_identity,
    private_access,
    verify,
)


class LiveRequest(QueryRequest):
    turnstile_token: str = Field(min_length=1, max_length=2048)


class OnlineRuntime(FullRuntime):
    def __init__(
        self,
        configured: OnlineSettings,
        quota: Quota,
        owner: UUID,
        provider: Callable[[], GeminiClient],
    ) -> None:
        settings = Settings(database_url=configured.online_database_url)
        super().__init__(
            settings,
            configured=ApiSettings(
                database_url=configured.online_database_url, llm_provider="gemini"
            ),
            client_factory=budget_factory(provider, quota, owner),
        )
        self.execution_settings = ExecutionSettings(
            query_database_url=configured.online_query_database_url
        )

    def executor(self, snapshot: Snapshot) -> SafeQueryExecutor:
        return SafeQueryExecutor(
            snapshot, Path("policies/gate.yaml"), self.execution_settings
        )


def create_app(
    settings: OnlineSettings | None = None,
    *,
    runtime_factory: Callable[[Quota, UUID], FullRuntime] | None = None,
    quota: Quota | None = None,
    verifier: Callable[[OnlineSettings, str], bool] = verify,
) -> FastAPI:
    configured = settings or OnlineSettings()
    client: GeminiClient | None = None
    lock = Lock()

    def provider() -> GeminiClient:
        nonlocal client
        with lock:
            if client is None:
                if GeminiSettings().gemini_timeout_seconds > 30:
                    raise ValueError("Online provider timeout exceeds limit")
                client = GeminiClient()
            return client

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        if client is not None:
            client.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(BodyLimit)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[configured.online_origin] if configured.online_origin else [],
        allow_methods=["POST", "GET"],
        allow_headers=["Content-Type", "Authorization"],
        allow_credentials=False,
    )
    app.add_middleware(Boundary)
    ledger = quota
    if configured.online_live_enabled and ledger is None:
        ledger = Quota(Settings(database_url=configured.online_database_url))

    def runtime(owner: UUID) -> FullRuntime:
        assert ledger is not None
        return (
            runtime_factory(ledger, owner)
            if runtime_factory
            else OnlineRuntime(configured, ledger, owner, provider)
        )

    def error(code: str, status: int) -> JSONResponse:
        return JSONResponse(
            {
                "code": code,
                "schema_context": "full",
                "message": (
                    "Live request unavailable. Recorded examples remain available."
                ),
            },
            status_code=status,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(
        request: HTTPRequest, exc: RequestValidationError
    ) -> JSONResponse:
        return error("invalid_request", 422)

    @app.exception_handler(Exception)
    async def failed(request: HTTPRequest, exc: Exception) -> JSONResponse:
        return error("dependency_unavailable", 503)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "healthy", "schema_context": "full"}

    @app.get("/ready")
    def ready() -> JSONResponse:
        if not configured.online_live_enabled:
            return error("live_disabled", 503)
        try:
            runtime(uuid4()).ready()
            return JSONResponse({"status": "ready", "schema_context": "full"})
        except Exception:
            return error("dependency_unavailable", 503)

    @app.post("/v1/query")
    def live(body: LiveRequest, request: HTTPRequest) -> JSONResponse:
        if not configured.online_live_enabled:
            return error("live_disabled", 503)
        if (
            request.headers.get("origin") != configured.online_origin
            or request.client is None
        ):
            return error("origin_rejected", 403)
        if not private_access(configured, request.headers.get("authorization")):
            return error("private_access_required", 403)
        assert ledger is not None
        visitor = peer_identity(
            request.client.host, configured.online_visitor_secret.get_secret_value()
        )
        owner = uuid4()
        active = False
        response = error("dependency_unavailable", 503)
        try:
            ledger.submission(visitor)
            if not verifier(configured, body.turnstile_token):
                return error("verification_failed", 403)
            ledger.begin(
                hashlib.sha256(body.turnstile_token.encode()).hexdigest(), owner
            )
            active = True
            result = query(runtime(owner), body.question, owner)
            response = JSONResponse(
                {**result.model_dump(mode="json"), "schema_context": "full"}
            )
            if len(response.body) > 1_048_576:
                response = error("response_too_large", 503)
        except Limited as exc:
            response = error(str(exc), 429)
        except ApiError as exc:
            response = error(exc.public.code, exc.status)
        except Exception:
            response = error("dependency_unavailable", 503)
        finally:
            if active:
                try:
                    ledger.finish(owner)
                except Exception:
                    response = error("dependency_unavailable", 503)
        return response

    return app


app = create_app()
