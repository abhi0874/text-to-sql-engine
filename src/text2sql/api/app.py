"""Minimal HTTP health API. Configuration is validated at startup."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from text2sql.config import Settings
from text2sql.db import check_database
from text2sql.errors import AppError
from text2sql.logging import configure_logging


class HealthResponse(BaseModel):
    status: Literal["healthy"]


class ErrorResponse(BaseModel):
    code: str
    message: str


def create_app(settings: Settings | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        configured = settings if settings is not None else Settings()
        configure_logging(configured.log_level)
        application.state.settings = configured
        yield

    application = FastAPI(
        title="Text-to-SQL Engine",
        lifespan=lifespan,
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

    return application


app = create_app()
