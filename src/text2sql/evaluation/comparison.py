"""Typed canonical results: aliases ignored, multiplicity and value types retained."""

import hashlib
import json
import math
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from text2sql.execution.models import ExecutionResult

Mode = Literal["ordered", "multiset"]


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()


def value_key(value: object, oid: int = 0) -> tuple[str, str]:
    if value is None:
        return ("null", "")
    if isinstance(value, bool):
        return ("bool", str(value))
    if isinstance(value, (int, Decimal)) or oid in {20, 21, 23, 1700}:
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError("Nonfinite numeric")
        # Decimal.normalize() rounds through the active decimal context. Do not
        # lose significant digits on large NUMERIC results.
        exact = format(number, "f")
        if "." in exact:
            exact = exact.rstrip("0").rstrip(".")
        return ("number", exact if number else "0")
    if isinstance(value, float) or oid in {700, 701}:
        number_float = float(str(value))
        if not math.isfinite(number_float):
            raise ValueError("Nonfinite float")
        return ("float", number_float.hex())
    if isinstance(value, datetime) or oid in {1114, 1184}:
        timestamp = (
            value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        )
        if timestamp.tzinfo is not None:
            timestamp = timestamp.astimezone(UTC)
        return ("datetime", timestamp.isoformat())
    if isinstance(value, date) or oid == 1082:
        return ("date", value.isoformat() if isinstance(value, date) else str(value))
    if isinstance(value, str) and oid in {0, 25, 1042, 1043, 19}:
        return ("text", value)
    raise ValueError("Unsupported comparison type")


def result_hash(result: ExecutionResult, mode: Mode) -> str:
    if not result.success or result.truncated:
        raise ValueError("Only complete successful results can be compared")
    width = len(result.columns)
    if len(result.column_type_oids) != width or any(
        len(r) != width for r in result.rows
    ):
        raise ValueError("Result type/column shape mismatch")
    rows = [
        [value_key(v, oid) for v, oid in zip(row, result.column_type_oids, strict=True)]
        for row in result.rows
    ]
    if mode == "multiset":
        rows.sort(key=lambda row: json.dumps(row, ensure_ascii=False))
    elif mode != "ordered":
        raise ValueError("Unknown comparison mode")
    return digest({"columns": width, "rows": rows})
