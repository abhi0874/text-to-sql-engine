"""Deterministic SQL validation only; this package has no database connections."""

from text2sql.gate.validator import validate

__all__ = ["validate"]
