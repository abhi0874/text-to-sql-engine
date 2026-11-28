"""Local query service; request-owned resources and safe HTTP boundaries."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Literal, cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from text2sql.api.errors import ApiError
from text2sql.api.middleware import BodyLimit
from text2sql.api.models import (
    PublicError,
    QueryRequest,
    QueryResponse,
    ReadyResponse,
    SchemaResponse,
    SearchResponse,
)
from text2sql.api.runtime import Runtime
from text2sql.api.service import query
from text2sql.audit.models import AuditPage, Outcome
from text2sql.config import Settings
from text2sql.db import check_database
from text2sql.demo.replay import router as demo_router
from text2sql.errors import AppError
from text2sql.logging import configure_logging


class HealthResponse(BaseModel):
    status: Literal["healthy"]


class ErrorResponse(BaseModel):
    code: str
    message: str


def create_app(
    settings: Settings | None = None,
    *,
    runtime_factory: Callable[[Settings], Runtime] = Runtime,
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configured = settings if settings is not None else Settings()
        configure_logging(configured.log_level)
        application.state.settings = configured
        application.state.runtime = runtime_factory(configured)
        try:
            yield
        finally:
            # Close the optional cached Gemini transport at application shutdown.
            application.state.runtime.close()
            del application.state.runtime

    application = FastAPI(
        title="Text-to-SQL Engine",
        lifespan=lifespan,
    )
    application.add_middleware(BodyLimit)
    application.include_router(demo_router())

    def runtime(request: Request) -> Runtime:
        return cast(Runtime, request.app.state.runtime)

    def safe_response(error: ApiError) -> JSONResponse:
        identifier = error.public.request_id
        return JSONResponse(
            status_code=error.status,
            content=error.public.model_dump(mode="json", exclude_none=True),
            headers={"X-Request-ID": str(identifier)} if identifier else {},
        )

    @application.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return safe_response(exc)

    @application.exception_handler(RequestValidationError)
    async def handle_validation(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return safe_response(ApiError("invalid_request", 422))

    @application.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        return safe_response(
            ApiError("internal_failed", 500, getattr(request.state, "request_id", None))
        )

    @application.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.as_dict())

    @application.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": ErrorResponse}},
    )
    async def health(request: Request) -> HealthResponse:
        configured: Settings = request.app.state.settings
        await check_database(configured)
        return HealthResponse(status="healthy")

    @application.post(
        "/v1/query",
        response_model=QueryResponse,
        responses={
            422: {"model": PublicError},
            413: {"model": PublicError},
            503: {"model": PublicError},
            500: {"model": PublicError},
        },
    )
    def query_route(
        body: QueryRequest, request: Request, response: Response
    ) -> QueryResponse:
        identifier = uuid4()
        request.state.request_id = identifier
        response.headers["X-Request-ID"] = str(identifier)
        return query(runtime(request), body.question, identifier)

    @application.get(
        "/ready",
        response_model=ReadyResponse,
        responses={503: {"model": ReadyResponse}},
    )
    def ready(request: Request, response: Response) -> ReadyResponse:
        try:
            runtime(request).ready()
        except Exception:
            response.status_code = 503
            return ReadyResponse(status="not_ready", code="dependency_unavailable")
        return ReadyResponse(status="ready", code="dependencies_ready")

    @application.get(
        "/v1/schema",
        response_model=SchemaResponse,
        responses={503: {"model": PublicError}},
    )
    def schema(request: Request) -> SchemaResponse:
        try:
            return runtime(request).schema()
        except Exception:
            raise ApiError("schema_unavailable", 503) from None

    @application.get(
        "/v1/schema/search",
        response_model=SearchResponse,
        responses={503: {"model": PublicError}},
    )
    def search(
        request: Request,
        q: Annotated[str, Query(min_length=1, max_length=4000)],
        top_k: Annotated[int, Query(ge=1, le=20)] = 5,
    ) -> SearchResponse:
        if not q.strip():
            raise ApiError("invalid_request", 422)
        try:
            return runtime(request).search(q.strip(), top_k)
        except Exception:
            raise ApiError("schema_unavailable", 503) from None

    @application.get(
        "/v1/audit", response_model=AuditPage, responses={503: {"model": PublicError}}
    )
    def audit(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        outcome: Outcome | None = None,
        before: UUID | None = None,
    ) -> AuditPage:
        try:
            return runtime(request).audit.page(limit, outcome, before)
        except Exception:
            raise ApiError("audit_unavailable", 503) from None

    return application


app = create_app()
