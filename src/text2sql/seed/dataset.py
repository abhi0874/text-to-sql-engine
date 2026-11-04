"""Version 1 synthetic records, stable IDs and dates; no external data sources."""

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from importlib.resources import files

Scalar = int | str | Decimal | date
Dataset = dict[str, list[tuple[Scalar, ...]]]
VERSION = 1
STATUSES = {
    "customers": ("active", "inactive", "prospect"),
    "orders": ("fulfilled", "open", "cancelled"),
    "purchase_orders": ("received", "open", "cancelled"),
    "invoices": ("paid", "partial", "unpaid"),
    "tickets": ("open", "resolved", "waiting"),
}


@dataclass(frozen=True)
class Table:
    name: str
    refs: tuple[tuple[str, str], ...]
    fields: tuple[str, ...]

    @property
    def columns(self) -> list[str]:
        return ["id", *[f"{name}_id" for name, _ in self.refs], *self.fields]


def tables() -> list[Table]:
    result = []
    for line in files(__package__).joinpath("tables.txt").read_text().splitlines():
        name, refs, fields = line.split("|")
        links = tuple((r.split(":")[0], r.split(":")[1]) for r in refs.split(",") if r)
        result.append(Table(name, links, tuple(filter(None, fields.split(",")))))
    return result


def generate(seed: int, scale: int = 1) -> Dataset:
    if scale < 1 or scale > 20:
        raise ValueError("scale must be between 1 and 20")
    rng = random.Random(seed)
    result: Dataset = {}
    for table in tables():
        count = (12 if not table.refs else 120) * scale
        if table.name in {
            "order_items",
            "invoice_lines",
            "ticket_messages",
            "stock_movements",
        }:
            count *= 3
        rows = []
        for ident in range(1, count + 1):
            row: list[Scalar] = [ident]
            for position, (_, parent) in enumerate(table.refs):
                row.append(
                    (ident - 1) % len(result[parent]) + 1
                    if position == 0
                    else rng.randint(1, len(result[parent]))
                )
            for field in table.fields:
                if field in {"name", "code"}:
                    value: Scalar = f"Synthetic {table.name} {ident:06d}"
                elif field.endswith("date"):
                    offset = 730 if field == "end_date" else rng.randrange(365)
                    value = date(2024, 1, 1) + timedelta(days=offset)
                elif field in {"quantity", "days", "rating"}:
                    value = rng.randint(1, 5 if field == "rating" else 50)
                elif field in {"status", "priority"}:
                    choices = (
                        ("low", "normal", "urgent")
                        if field == "priority"
                        else STATUSES.get(table.name, ("active", "pending", "closed"))
                    )
                    value = rng.choices(choices, weights=[6, 3, 1])[0]
                else:
                    value = (Decimal(rng.randint(100, 100000)) / 100).quantize(
                        Decimal("0.01")
                    )
                row.append(value)
            rows.append(tuple(row))
        result[table.name] = rows
    # Invoice lines mirror sold lines, with reconciled totals and payment states.
    result["invoice_lines"] = list(result["order_items"])
    invoices: list[tuple[Scalar, ...]] = []
    payments: list[tuple[Scalar, ...]] = []
    for invoice_row in result["invoices"]:
        invoice_id, order_id, terms_id, issued, _, status = invoice_row
        total = sum(
            (
                Decimal(str(line[3])) * Decimal(str(line[4]))
                for line in result["order_items"]
                if line[1] == order_id
            ),
            Decimal("0.00"),
        )
        invoices.append((invoice_id, order_id, terms_id, issued, total, status))
        if status != "unpaid":
            amount = (
                total if status == "paid" else (total / 2).quantize(Decimal("0.01"))
            )
            payments.append((len(payments) + 1, invoice_id, 1, issued, amount))
    result["invoices"] = invoices
    result["payments"] = payments
    return result


def fingerprint(data: Dataset) -> str:
    canonical = {
        name: sorted(rows, key=lambda row: str(row[0]))
        for name, rows in sorted(data.items())
    }
    return hashlib.sha256(
        json.dumps(
            canonical, default=str, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
