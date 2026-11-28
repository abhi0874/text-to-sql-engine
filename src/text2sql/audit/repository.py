"""Parameterized application-role audit persistence, each operation committed alone."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from text2sql.audit.models import AuditDetails, AuditPage, AuditRecord, Outcome
from text2sql.config import Settings


class AuditUnavailable(Exception):
    def __init__(self) -> None:
        super().__init__("Audit storage unavailable")


@contextmanager
def application_connection(settings: Settings) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(
        settings.database_url.get_secret_value(),
        connect_timeout=3,
        options="-c statement_timeout=3000",
    ) as conn:
        if conn.execute("SELECT current_user, session_user").fetchone() != (
            "text2sql_app",
            "text2sql_app",
        ):
            raise AuditUnavailable()
        yield conn


class AuditRepository:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def start(self, request_id: UUID, question: str) -> None:
        try:
            with application_connection(self.settings) as conn:
                conn.execute(
                    "INSERT INTO audit.requests(request_id,question,outcome) "
                    "VALUES (%s,%s,%s)",
                    (request_id, question, Outcome.STARTED.value),
                )
        except Exception:
            raise AuditUnavailable() from None

    def finish(
        self,
        request_id: UUID,
        outcome: Outcome,
        details: AuditDetails,
        duration_ms: float,
    ) -> None:
        try:
            if outcome == Outcome.STARTED:
                raise ValueError("Final outcome required")
            with application_connection(self.settings) as conn:
                row = conn.execute(
                    "UPDATE audit.requests SET outcome=%s,details=%s,duration_ms=%s,"
                    "completed_at=clock_timestamp() WHERE request_id=%s AND outcome=%s "
                    "RETURNING request_id",
                    (
                        outcome.value,
                        Jsonb(details.model_dump(mode="json")),
                        duration_ms,
                        request_id,
                        Outcome.STARTED.value,
                    ),
                ).fetchone()
                if row != (request_id,):
                    raise AuditUnavailable()
        except Exception:
            raise AuditUnavailable() from None

    def page(
        self,
        limit: int = 25,
        outcome: Outcome | None = None,
        before: UUID | None = None,
    ) -> AuditPage:
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("Audit limit must be between 1 and 100")
        try:
            with application_connection(self.settings) as conn:
                rows = conn.execute(
                    "SELECT request_id,created_at,completed_at,question,"
                    "outcome,duration_ms,details "
                    "FROM audit.requests WHERE (%s::text IS NULL OR outcome=%s) "
                    "AND (%s::uuid IS NULL OR (created_at,request_id) < "
                    "(SELECT created_at,request_id FROM audit.requests "
                    "WHERE request_id=%s)) "
                    "ORDER BY created_at DESC,request_id DESC LIMIT %s",
                    (
                        outcome.value if outcome else None,
                        outcome.value if outcome else None,
                        before,
                        before,
                        limit,
                    ),
                ).fetchall()
            records = tuple(
                AuditRecord(
                    request_id=r[0],
                    created_at=r[1],
                    completed_at=r[2],
                    question=r[3],
                    outcome=r[4],
                    duration_ms=r[5],
                    details=AuditDetails.model_validate(r[6]),
                )
                for r in rows
            )
            return AuditPage(
                records=records,
                next_cursor=records[-1].request_id if len(records) == limit else None,
            )
        except Exception:
            raise AuditUnavailable() from None
