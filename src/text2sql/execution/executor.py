"""The sole public analytical execution facade: gate first, bounded execution."""

import logging
from pathlib import Path
from types import TracebackType
from typing import Self
from uuid import uuid4

import psycopg
from psycopg import sql as pgsql
from psycopg_pool import PoolClosed, PoolTimeout, TooManyRequests

from text2sql.catalog.models import Snapshot
from text2sql.execution.explain import check_cost, total_cost
from text2sql.execution.models import ErrorCode, ExecutionFailure, ExecutionResult
from text2sql.execution.pool import QueryPool
from text2sql.execution.settings import ExecutionSettings
from text2sql.execution.values import json_value
from text2sql.gate import validate
from text2sql.gate.policy import GatePolicy

logger = logging.getLogger(__name__)


class SafeQueryExecutor:
    def __init__(
        self,
        snapshot: Snapshot,
        policy: GatePolicy | Path,
        settings: ExecutionSettings,
    ) -> None:
        self._snapshot = snapshot
        self._policy = policy
        # Revalidate even a model_copy/model_construct supplied by a caller.
        self._settings = ExecutionSettings.model_validate(settings.model_dump())
        self._pool = QueryPool(self._settings)

    def open(self) -> None:
        self._pool.open()

    def close(self) -> None:
        self._pool.close()

    def check_ready(self) -> None:
        """Readiness only; generated SQL must still enter execute()."""
        self._pool.check_ready()

    def __enter__(self) -> Self:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def execute(self, sql: str) -> ExecutionResult:
        cost = None
        stage = "gate"
        settings = self._settings
        try:
            gate = validate(sql, self._snapshot, self._policy)
            if not gate.accepted:
                return ExecutionResult(
                    success=False,
                    error=ExecutionFailure(ErrorCode.GATE).error,
                    gate_violations=gate.violations,
                )
            if (
                gate.violations
                or not gate.safe_sql
                or not gate.safe_sql.strip()
                or type(gate.effective_limit) is not int
                or not 0 <= gate.effective_limit <= 100
            ):
                raise ExecutionFailure(ErrorCode.INVALID_GATE)
            stage = "acquire"
            with self._pool._pool.connection() as conn:
                stage = "transaction"
                with conn.transaction():
                    conn.execute(
                        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
                    )
                    conn.execute("SET LOCAL search_path = pg_catalog")
                    conn.execute(
                        "SELECT set_config('statement_timeout', %s, true)",
                        (str(settings.execution_statement_timeout_ms),),
                    )
                    stage = "explain"
                    with conn.cursor() as plan_cursor:
                        plan_cursor.execute(
                            pgsql.SQL("EXPLAIN (FORMAT JSON) ")
                            + pgsql.SQL(gate.safe_sql)
                        )
                        row = plan_cursor.fetchone()
                        if row is None or len(row) != 1:
                            raise ExecutionFailure(ErrorCode.EXPLAIN)
                        cost = total_cost(row[0])
                    check_cost(cost, settings.execution_max_cost)
                    stage = "execute"
                    # A named cursor is server-side: fetchmany bounds transfer to
                    # Python, unlike fetchmany on a buffered client-side result.
                    with conn.cursor(name="query_" + uuid4().hex) as cursor:
                        cursor.execute(gate.safe_sql)
                        batch = cursor.fetchmany(settings.execution_row_cap + 1)
                        if cursor.description is None:
                            raise ExecutionFailure(ErrorCode.DATABASE)
                        columns = tuple(column.name for column in cursor.description)
                        rows = tuple(
                            tuple(json_value(v) for v in row)
                            for row in batch[: settings.execution_row_cap]
                        )
                        result = ExecutionResult(
                            success=True,
                            safe_sql=gate.safe_sql,
                            effective_limit=gate.effective_limit,
                            columns=columns,
                            column_type_oids=tuple(
                                c.type_code for c in cursor.description
                            ),
                            rows=rows,
                            returned_row_count=len(rows),
                            truncated=len(batch) > settings.execution_row_cap,
                            estimated_cost=cost,
                            cost_threshold=settings.execution_max_cost,
                        )
            # Don't return success until cursor, transaction and checkout exited.
            return result
        except ExecutionFailure as error:
            failure = error
        except psycopg.errors.QueryCanceled:
            failure = ExecutionFailure(ErrorCode.TIMEOUT)
        except (PoolClosed, PoolTimeout, TooManyRequests):
            failure = ExecutionFailure(ErrorCode.POOL)
        except psycopg.Error:
            code = (
                ErrorCode.POOL
                if stage == "acquire"
                else (ErrorCode.EXPLAIN if stage == "explain" else ErrorCode.DATABASE)
            )
            failure = ExecutionFailure(code)
        except Exception:
            failure = ExecutionFailure(ErrorCode.INTERNAL)
        logger.warning("Analytical execution failed: %s", failure.error.code.value)
        return ExecutionResult(
            success=False,
            error=failure.error,
            estimated_cost=cost,
            cost_threshold=settings.execution_max_cost,
        )
