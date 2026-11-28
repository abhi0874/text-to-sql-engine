"""Safe analytical execution; no pools are opened at import time."""

from text2sql.execution.executor import SafeQueryExecutor
from text2sql.execution.models import ExecutionResult
from text2sql.execution.settings import ExecutionSettings

__all__ = ["ExecutionResult", "ExecutionSettings", "SafeQueryExecutor"]
