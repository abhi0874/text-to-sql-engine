from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from text2sql.evaluation.comparison import digest, result_hash, value_key
from text2sql.execution.models import ExecutionResult


def test_order_duplicates_columns_and_aliases() -> None:
    a = ExecutionResult(
        success=True,
        columns=("name",),
        column_type_oids=(25,),
        rows=(("a",), ("a",), ("b",)),
    )
    reordered = a.model_copy(update={"rows": (("b",), ("a",), ("a",))})
    assert result_hash(a, "multiset") == result_hash(reordered, "multiset")
    assert result_hash(a, "ordered") != result_hash(reordered, "ordered")
    fewer = a.model_copy(update={"rows": (("a",), ("b",))})
    assert result_hash(a, "multiset") != result_hash(fewer, "multiset")
    assert result_hash(a, "ordered") == result_hash(
        a.model_copy(update={"columns": ("alias",)}), "ordered"
    )
    extra = ExecutionResult(
        success=True,
        columns=("x", "y"),
        column_type_oids=(25, 25),
        rows=(("a", "a"), ("a", "a"), ("b", "b")),
    )
    assert result_hash(a, "ordered") != result_hash(extra, "ordered")
    assert digest({"b": 2, "a": "é"}) == digest({"a": "é", "b": 2})


@pytest.mark.parametrize(
    "a,b",
    [
        (True, 1),
        (False, 0),
        (1, "1"),
        (1, 1.0),
        (None, "null"),
        (date(2024, 1, 1), "2024-01-01"),
        (datetime(2024, 1, 1), "2024-01-01T00:00:00"),
    ],
)
def test_types_do_not_collapse(a: object, b: object) -> None:
    assert value_key(a) != value_key(b)


def test_exact_numbers_and_temporal_normalization() -> None:
    assert value_key(Decimal("123456789012345678901234567890.123456789")) == (
        "number",
        "123456789012345678901234567890.123456789",
    )
    assert value_key(Decimal("1.000")) == value_key(1) == value_key("1.00", 1700)
    assert value_key(Decimal("-0.000")) == value_key(0)
    assert value_key("2024-01-01", 1082) == value_key(date(2024, 1, 1))
    assert value_key("2024-01-01T05:30:00+05:30", 1184) == value_key(
        datetime(2024, 1, 1, tzinfo=UTC)
    )
    assert value_key(
        datetime(2024, 1, 1, 5, 30, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    ) == value_key(datetime(2024, 1, 1, tzinfo=UTC))
    assert value_key(0.1 + 0.2) != value_key(0.3)
    assert value_key(0.3) == value_key("0.3", 701)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), Decimal("NaN"), {}, []])
def test_unsupported_values_fail(value: object) -> None:
    with pytest.raises(ValueError):
        value_key(value)


@pytest.mark.parametrize(
    "change",
    [
        {"success": False},
        {"truncated": True},
        {"column_type_oids": ()},
        {"rows": ((1, 2),)},
    ],
)
def test_invalid_execution_cannot_match(change: dict[str, object]) -> None:
    result = ExecutionResult(
        success=True, columns=("x",), column_type_oids=(23,), rows=((1,),)
    )
    with pytest.raises(ValueError):
        result_hash(result.model_copy(update=change), "ordered")
