"""Validated fixed recording index and static presentation routes."""

import hashlib
import json
import re
from pathlib import Path
from typing import Literal, Self

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

ROOT = Path(__file__).resolve().parents[3]


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Provenance(Strict):
    source_kind: Literal["step10-live"]
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    question_id: str
    repeat: int = Field(ge=1, le=3)
    note: str


class Violation(Strict):
    code: str
    category: str


class Session(Strict):
    version: Literal["demo-session-v1"]
    session_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    recording_type: Literal["pruned_success", "security_block", "full_success"]
    title: str = Field(min_length=1)
    description: str
    question: str = Field(min_length=1)
    context_mode: Literal["pruned", "full"]
    selected_tables: list[str]
    candidate_sql: str
    final_safe_sql: str | None
    validation_outcome: Literal["accepted", "blocked"]
    violations: list[Violation]
    retry_count: int = Field(ge=0, le=2)
    retry_allowed: bool
    columns: list[str]
    rows: list[list[JsonValue]]
    row_count: int = Field(ge=0, le=100)
    truncated: bool
    executed: bool
    provenance: Provenance
    model: str
    prompt_version: str

    @model_validator(mode="after")
    def consistent(self) -> Self:
        kind = (
            "security_block"
            if self.validation_outcome == "blocked"
            else "full_success"
            if self.context_mode == "full"
            else "pruned_success"
        )
        if self.recording_type != kind:
            raise ValueError("Recording type disagrees with outcome/context")
        if self.row_count != len(self.rows) or any(
            len(r) != len(self.columns) for r in self.rows
        ):
            raise ValueError("Inconsistent recorded result")
        if self.validation_outcome == "blocked":
            if (
                self.executed
                or self.rows
                or self.columns
                or self.final_safe_sql
                or self.retry_allowed
                or not self.violations
            ):
                raise ValueError("Blocked recording must not execute or retry")
        elif not self.executed or not self.final_safe_sql or self.violations:
            raise ValueError("Accepted recording requires safe execution evidence")
        return self


class Entry(Strict):
    session_id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,63}$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Index(Strict):
    version: Literal["demo-bundle-v1"]
    sessions: list[Entry]
    bundle_sha256: str


def load_bundle(
    directory: Path = ROOT / "recordings",
) -> tuple[dict[str, Session], str]:
    index = Index.model_validate_json((directory / "index.json").read_text())
    if digest([i.model_dump() for i in index.sessions]) != index.bundle_sha256:
        raise ValueError("Recording index integrity failure")
    sessions = {}
    for entry in index.sessions:
        raw = json.loads((directory / (entry.session_id + ".json")).read_text())
        session = Session.model_validate(raw)
        if (
            session.session_id != entry.session_id
            or digest(raw) != entry.sha256
            or entry.session_id in sessions
        ):
            raise ValueError("Recording integrity failure")
        sessions[entry.session_id] = session
    if {s.recording_type for s in sessions.values()} != {
        "pruned_success",
        "security_block",
        "full_success",
    }:
        raise ValueError("Required sessions missing")
    return sessions, index.bundle_sha256


def router() -> APIRouter:
    routes = APIRouter()

    @routes.get("/demo", include_in_schema=False)
    def page() -> FileResponse:
        return FileResponse(
            ROOT / "web/index.html",
            headers={
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; "
                "style-src 'self'; connect-src 'self'; img-src 'self' data:; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @routes.get("/demo/assets/{name}", include_in_schema=False)
    def asset(name: str) -> FileResponse:
        allowed = {
            "style.css": "text/css",
            **dict.fromkeys(
                (
                    "app.js",
                    "workspace.js",
                    "schema.js",
                    "theme.js",
                    "local-recordings.js",
                ),
                "text/javascript",
            ),
        }
        if name not in allowed:
            raise HTTPException(404, "Unknown asset")
        return FileResponse(ROOT / "web" / name, media_type=allowed[name])

    @routes.get("/v1/demo/sessions", include_in_schema=False)
    def listing() -> dict[str, object]:
        sessions, sha = load_bundle()
        return {
            "bundle_sha256": sha,
            "sessions": [
                {
                    "session_id": s.session_id,
                    "title": s.title,
                    "description": s.description,
                    "context_mode": s.context_mode,
                }
                for s in sessions.values()
            ],
        }

    @routes.get(
        "/v1/demo/sessions/{session_id:path}",
        response_model=Session,
        include_in_schema=False,
    )
    def session(session_id: str) -> Session:
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,63}", session_id):
            raise HTTPException(404, "Unknown recording")
        sessions, _ = load_bundle()
        if session_id not in sessions:
            raise HTTPException(404, "Unknown recording")
        return sessions[session_id]

    return routes
