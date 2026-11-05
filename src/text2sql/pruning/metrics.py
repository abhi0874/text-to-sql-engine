"""Retrieval math and explicitly identified schema-context tokenizer counts."""

from collections.abc import Sequence
from statistics import mean, median

from pydantic import Field

from text2sql.catalog.models import Frozen
from text2sql.pruning.models import ScoredTable


class TokenReduction(Frozen):
    full_tokens: int
    pruned_tokens: int
    removed_tokens: int
    reduction_percent: float


def token_reduction(full: int, pruned: int) -> TokenReduction:
    if full <= 0 or pruned < 0:
        raise ValueError(
            "Token counts require positive full context and nonnegative pruned context"
        )
    return TokenReduction(
        full_tokens=full,
        pruned_tokens=pruned,
        removed_tokens=full - pruned,
        reduction_percent=100 * (full - pruned) / full,
    )


def recall_at_k(gold: Sequence[str], ranking: Sequence[str], k: int) -> float:
    if not gold or k < 1:
        raise ValueError("Recall requires nonempty gold and positive k")
    return len(set(gold) & set(ranking[:k])) / len(set(gold))


def macro_mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("Cannot aggregate an empty benchmark")
    return float(mean(values))


class BenchmarkItem(Frozen):
    id: str
    domain: str
    category: str
    question: str = Field(min_length=1, max_length=10000)
    gold_tables: tuple[str, ...] = Field(min_length=1)


class Benchmark(Frozen):
    version: str
    construction: str
    items: tuple[BenchmarkItem, ...] = Field(min_length=1)


class QuestionMetrics(Frozen):
    id: str
    question: str
    gold_tables: tuple[str, ...]
    ranking: tuple[ScoredTable, ...]
    recall_at_k: dict[int, float]
    expanded_gold_coverage: float
    final_tables: tuple[str, ...]
    bridge_tables: tuple[str, ...]
    disconnected_components: tuple[tuple[str, ...], ...]
    selected_columns: dict[str, tuple[str, ...]]
    context: str
    tokens: TokenReduction


class AggregateMetrics(Frozen):
    recall_at_k: dict[int, float]
    expanded_gold_coverage: float
    average_bridges: float
    average_final_tables: float
    disconnected_questions: int
    mean_token_reduction_percent: float
    median_token_reduction_percent: float
    min_token_reduction_percent: float
    max_token_reduction_percent: float
    mean_full_tokens: float
    mean_pruned_tokens: float


def aggregate(results: Sequence[QuestionMetrics]) -> AggregateMetrics:
    if not results or any(
        set(r.recall_at_k) != set(results[0].recall_at_k) for r in results
    ):
        raise ValueError("Results must be nonempty with identical k values")
    reductions = [r.tokens.reduction_percent for r in results]
    return AggregateMetrics(
        recall_at_k={
            k: macro_mean([r.recall_at_k[k] for r in results])
            for k in sorted(results[0].recall_at_k)
        },
        expanded_gold_coverage=macro_mean([r.expanded_gold_coverage for r in results]),
        average_bridges=float(mean(len(r.bridge_tables) for r in results)),
        average_final_tables=float(mean(len(r.final_tables) for r in results)),
        disconnected_questions=sum(len(r.disconnected_components) > 1 for r in results),
        mean_token_reduction_percent=macro_mean(reductions),
        median_token_reduction_percent=float(median(reductions)),
        min_token_reduction_percent=min(reductions),
        max_token_reduction_percent=max(reductions),
        mean_full_tokens=float(mean(r.tokens.full_tokens for r in results)),
        mean_pruned_tokens=float(mean(r.tokens.pruned_tokens for r in results)),
    )
