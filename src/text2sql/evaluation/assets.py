"""Strict frozen benchmark loading, leakage checks and structural metadata checks."""

import json
import re
from collections import Counter
from pathlib import Path
from typing import Literal

import sqlglot
from pydantic import BaseModel, ConfigDict

from text2sql.evaluation.checks import require
from text2sql.evaluation.comparison import Mode, digest

ROOT = Path("eval")


class Item(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str
    question: str
    domains: tuple[str, ...]
    complexity: Literal["simple", "complex"]
    reasons: tuple[str, ...]
    gold_sql: str
    comparison: Mode
    gold_tables: tuple[str, ...]
    allow_empty: bool


class Benchmark(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    version: str
    dataset_fingerprint: str
    schema_fingerprint: str
    items: tuple[Item, ...]

    @property
    def sha256(self) -> str:
        return digest(self.model_dump(mode="json"))


def normalized(text: str) -> str:
    return re.sub(r"\W+", " ", text.casefold()).strip()


def validate_freeze() -> None:
    manifest = json.loads((ROOT / "questions/freeze-v1.json").read_text())
    for name, sha256 in manifest["assets"].items():
        path = ROOT / name[5:] if name.startswith("eval/") else Path(name)
        require(digest(json.loads(path.read_text())) == sha256, (name, "Asset drift"))


def load() -> Benchmark:
    benchmark = Benchmark.model_validate_json(
        (ROOT / "questions/benchmark-v1.json").read_text()
    )
    require(len(benchmark.items) >= 100)
    require(sum(i.complexity == "complex" for i in benchmark.items) >= 50)
    require(len({i.id for i in benchmark.items}) == len(benchmark.items))
    require(
        len({normalized(i.question) for i in benchmark.items}) == len(benchmark.items)
    )
    forbidden = json.loads(Path("src/text2sql/generation/examples-v1.json").read_text())
    forbidden += json.loads((ROOT / "benchmarks/retrieval-v1.json").read_text())[
        "items"
    ]
    require(
        not {normalized(i.question) for i in benchmark.items}
        & {normalized(i["question"]) for i in forbidden}
    )
    domains = {d for i in benchmark.items for d in i.domains}
    require(domains == {"customers", "sales", "inventory", "hr", "finance", "support"})
    require(any(len(i.domains) > 1 for i in benchmark.items))
    for item in benchmark.items:
        tree = sqlglot.parse_one(item.gold_sql, read="postgres")
        tables = {
            "business." + t.name
            for t in tree.find_all(sqlglot.exp.Table)
            if t.db == "business"
        }
        require(tables == set(item.gold_tables))
        require(bool(item.reasons) == (item.complexity == "complex"))
        if item.complexity == "complex":
            require(
                len(tables) >= 3
                or any(
                    tree.find(kind)
                    for kind in (
                        sqlglot.exp.Subquery,
                        sqlglot.exp.CTE,
                        sqlglot.exp.Window,
                        sqlglot.exp.Having,
                        sqlglot.exp.Case,
                        sqlglot.exp.Exists,
                    )
                )
                or len(list(tree.find_all(sqlglot.exp.Select))) > 1
            )
        if item.comparison == "ordered":
            require(tree.args.get("order") is not None)
    validate_freeze()
    return benchmark


def summary(benchmark: Benchmark) -> dict[str, object]:
    return dict(
        version=benchmark.version,
        sha256=benchmark.sha256,
        questions=len(benchmark.items),
        complex=sum(i.complexity == "complex" for i in benchmark.items),
        domains=dict(Counter(d for i in benchmark.items for d in i.domains)),
        cross_domain=sum(len(i.domains) > 1 for i in benchmark.items),
        leakage="PASS",
    )
