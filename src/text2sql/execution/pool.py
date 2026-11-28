"""Explicitly owned query-role pool with sanitized background diagnostics."""

import logging
import math
from typing import Any

import psycopg
from psycopg_pool import ConnectionPool

from text2sql.execution.models import ErrorCode, ExecutionFailure
from text2sql.execution.settings import QUERY_ROLE, ExecutionSettings


class _SafePoolLog(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # psycopg_pool background messages may interpolate connection exceptions.
        record.msg = "Execution pool lifecycle event"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        return True


def _identity(conn: psycopg.Connection[Any]) -> None:
    with conn.cursor() as cur:
        cur.execute("SELECT current_user, session_user")
        if cur.fetchone() != (QUERY_ROLE, QUERY_ROLE):
            raise ExecutionFailure(ErrorCode.POOL)


def _reset(conn: psycopg.Connection[Any]) -> None:
    # Pool core rolls back aborted/open transactions first; autocommit is enabled.
    # Discard portals, prepared statements and session settings before reuse.
    conn.execute("DISCARD ALL")


class QueryPool:
    def __init__(self, settings: ExecutionSettings) -> None:
        logger = logging.getLogger("psycopg.pool")
        if not any(isinstance(f, _SafePoolLog) for f in logger.filters):
            logger.addFilter(_SafePoolLog())
        self._timeout = settings.execution_acquire_timeout
        self._pool: ConnectionPool[psycopg.Connection[tuple[Any, ...]]] = (
            ConnectionPool(
                settings.query_database_url.get_secret_value(),
                min_size=settings.execution_pool_min_size,
                max_size=settings.execution_pool_max_size,
                timeout=self._timeout,
                max_waiting=8,
                open=False,
                kwargs={
                    "autocommit": True,
                    "prepare_threshold": None,
                    "connect_timeout": max(1, math.ceil(self._timeout)),
                },
                configure=_identity,
                reset=_reset,
                name="text2sql-execution",
                num_workers=1,
            )
        )

    def open(self) -> None:
        try:
            self._pool.open(wait=True, timeout=self._timeout)
        except Exception:
            self.close()
            raise ExecutionFailure(ErrorCode.POOL) from None

    def close(self) -> None:
        self._pool.close(timeout=self._timeout)

    def check_ready(self) -> None:
        """Verify acquired connection identity without analytical SQL."""
        try:
            with self._pool.connection() as conn:
                _identity(conn)
        except Exception:
            raise ExecutionFailure(ErrorCode.POOL) from None
