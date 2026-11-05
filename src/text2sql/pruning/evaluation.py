"""Explicit local semantic benchmark; never run by ordinary test/check targets."""

import importlib
import json
import subprocess
from collections.abc import Callable
from importlib.metadata import version
from pathlib import Path
from typing import Any

import psycopg
from pgvector.psycopg import register_vector
from pydantic import Field

from text2sql.catalog.descriptions import CatalogError, fixture_describer
from text2sql.catalog.embeddings import Embedder, SentenceEmbedder, validate_vectors
from text2sql.catalog.introspection import introspect
from text2sql.catalog.models import Frozen, Snapshot, canonical, digest
from text2sql.catalog.refresh import RefreshSummary, refresh
from text2sql.pruning.metrics import (
    AggregateMetrics,
    Benchmark,
    QuestionMetrics,
    aggregate,
    recall_at_k,
    token_reduction,
)
from text2sql.pruning.models import PruningError, PruningSettings
from text2sql.pruning.retrieval import assemble, table_ranking, validate_catalog


class EvaluationSettings(PruningSettings):
    benchmark_path: Path = Path("eval/benchmarks/retrieval-v1.json")
    results_directory: Path = Path("eval/results")
    recall_k: tuple[int, ...] = (3, 5, 8, 10)
    evaluation_tokenizer: str = Field(min_length=1)
    evaluation_tokenizer_revision: str = Field(min_length=1)


def load_token_counter(settings: EvaluationSettings) -> Callable[[str], int]:
    module = importlib.import_module("transformers")
    tokenizer = module.AutoTokenizer.from_pretrained(
        settings.evaluation_tokenizer,
        revision=settings.evaluation_tokenizer_revision,
        local_files_only=True,
        trust_remote_code=False,
    )

    def count(text: str) -> int:
        return len(tokenizer.encode(text, add_special_tokens=False, truncation=False))

    return count


def evaluate_items(
    conn: psycopg.Connection[Any],
    snapshot: Snapshot,
    benchmark: Benchmark,
    settings: EvaluationSettings,
    embedder: Embedder,
    count_tokens: Callable[[str], int],
) -> tuple[QuestionMetrics, ...]:
    available = {f"{t.schema_name}.{t.name}" for t in snapshot.tables}
    if len({item.id for item in benchmark.items}) != len(benchmark.items):
        raise PruningError("Benchmark IDs must be unique")
    if any(not set(item.gold_tables) <= available for item in benchmark.items):
        raise PruningError("Benchmark gold tables are absent from the schema")
    if not settings.recall_k or any(k < 1 or k > 50 for k in settings.recall_k):
        raise PruningError("Evaluation k values must be in 1–50")
    results = []
    for item in benchmark.items:
        vector = validate_vectors(
            embedder.embed([item.question]), 1, embedder.dimension
        )[0]
        if not any(vector):
            raise PruningError("A zero question vector cannot be ranked")
        ranking = table_ranking(
            conn, vector, max(*settings.recall_k, settings.table_top_k)
        )
        pruned = assemble(
            conn,
            snapshot,
            item.question,
            settings,
            vector,
            ranking[: settings.table_top_k],
        )
        initial = tuple(c.table.label for c in ranking)
        final = tuple(t.table.label for t in pruned.tables)
        results.append(
            QuestionMetrics(
                id=item.id,
                question=item.question,
                gold_tables=item.gold_tables,
                ranking=ranking,
                recall_at_k={
                    k: recall_at_k(item.gold_tables, initial, k)
                    for k in settings.recall_k
                },
                expanded_gold_coverage=recall_at_k(item.gold_tables, final, len(final)),
                final_tables=final,
                bridge_tables=tuple(
                    t.table.label for t in pruned.tables if t.reason == "bridge"
                ),
                disconnected_components=pruned.expansion.components,
                selected_columns={
                    t.table.label: tuple(c.metadata.name for c in t.columns)
                    for t in pruned.tables
                },
                context=pruned.context,
                tokens=token_reduction(
                    count_tokens(pruned.full_context), count_tokens(pruned.context)
                ),
            )
        )
    return tuple(results)


class EvaluationReport(Frozen):
    benchmark_version: str
    benchmark_fingerprint: str
    benchmark_items: int
    code_git_revision: str
    catalog_schema_fingerprint: str
    embedding_provider: str
    embedding_provenance: str
    packages: dict[str, str]
    tokenizer_identifier: str
    tokenizer_revision: str
    tokenizer_definition: str
    pruning_configuration: dict[str, int]
    recall_k: tuple[int, ...]
    catalog_refresh: RefreshSummary
    aggregate: AggregateMetrics
    per_question: tuple[QuestionMetrics, ...]


def write_report(report: EvaluationReport, directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    content = report.model_dump_json(indent=2) + "\n"
    filename = (
        f"{report.benchmark_version}-{report.code_git_revision[:12]}-"
        f"{digest(content)[:12]}.json"
    )
    path = directory / filename
    if path.exists():
        if path.read_text() != content:
            raise PruningError("Refusing to overwrite different evaluation results")
    else:
        with path.open("x") as output:
            output.write(content)
    return path


def run_evaluation(settings: EvaluationSettings) -> tuple[EvaluationReport, Path]:
    if (
        settings.embedding_provider != "sentence-transformers"
        or not settings.embedding_local_files_only
    ):
        raise PruningError(
            "Semantic evaluation requires the real local-files-only provider"
        )
    # Artifacts must identify actual committed production code and benchmark content.
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=normal"], text=True
    ).strip():
        raise PruningError(
            "Commit the evaluation code and benchmark before recording metrics"
        )
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    for identifier in (settings.embedding_model, settings.evaluation_tokenizer):
        if identifier is None or Path(identifier).is_absolute():
            raise PruningError(
                "Recorded model/tokenizer identifiers must not be absolute paths"
            )
    benchmark = Benchmark.model_validate_json(settings.benchmark_path.read_text())
    if len(benchmark.items) < 30:
        raise PruningError(
            "Semantic acceptance requires at least 30 benchmark questions"
        )
    embedder = SentenceEmbedder(settings)
    refreshed = refresh(settings, fixture_describer(), embedder)
    count = load_token_counter(settings)
    with psycopg.connect(settings.database_url.get_secret_value()) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        conn.execute("SELECT pg_advisory_xact_lock_shared(1782341)")
        register_vector(conn)
        snapshot = introspect(conn, settings.catalog_schemas)
        validate_catalog(conn, snapshot, embedder)
        results = evaluate_items(conn, snapshot, benchmark, settings, embedder, count)
    config = {
        key: int(getattr(settings, key))
        for key in (
            "table_top_k",
            "max_join_hops",
            "max_expanded_tables",
            "column_candidates_per_table",
            "bridge_column_candidates",
            "max_columns_per_table",
        )
    }
    report = EvaluationReport(
        benchmark_version=benchmark.version,
        benchmark_fingerprint=digest(benchmark.model_dump_json()),
        benchmark_items=len(results),
        code_git_revision=revision,
        catalog_schema_fingerprint=snapshot.fingerprint,
        embedding_provider="sentence-transformers",
        embedding_provenance=embedder.provenance,
        packages={
            name: version(name)
            for name in (
                "sentence-transformers",
                "transformers",
                "torch",
                "pgvector",
                "psycopg",
            )
        },
        tokenizer_identifier=settings.evaluation_tokenizer,
        tokenizer_revision=settings.evaluation_tokenizer_revision,
        tokenizer_definition=(
            "Transformers encode; add_special_tokens=False; "
            "truncation=False; schema context only"
        ),
        pruning_configuration=config,
        recall_k=settings.recall_k,
        catalog_refresh=refreshed,
        aggregate=aggregate(results),
        per_question=results,
    )
    return report, write_report(report, settings.results_directory)


def main() -> None:
    try:
        report, path = run_evaluation(EvaluationSettings())
        print(
            canonical(
                {
                    "result": path.as_posix(),
                    "model": json.loads(report.embedding_provenance),
                    "tokenizer": report.tokenizer_identifier,
                    "questions": report.benchmark_items,
                    "aggregate": report.aggregate.model_dump(mode="json"),
                }
            )
        )
    except (PruningError, CatalogError) as error:
        raise SystemExit(error.public_message) from None
    except Exception:
        raise SystemExit(
            "Local pruning evaluation failed; "
            "check configuration and cached model files."
        ) from None


if __name__ == "__main__":
    main()
