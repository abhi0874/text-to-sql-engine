"""Explicit human-started local evaluation. No hidden live calls or model pulls."""

import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psycopg

from text2sql.catalog.descriptions import fixture_describer
from text2sql.catalog.embeddings import SentenceEmbedder
from text2sql.catalog.models import Snapshot
from text2sql.catalog.refresh import refresh
from text2sql.evaluation.assets import load
from text2sql.evaluation.checks import require
from text2sql.evaluation.comparison import digest
from text2sql.evaluation.harness import Harness, metadata
from text2sql.evaluation.live_io import (
    RESULTS,
    STATE,
    live_lock,
    publish,
    read_runs,
    require_prefix,
    tree_identity,
    write_state,
)
from text2sql.evaluation.live_models import (
    PRIMARY,
    Boundary,
    Environment,
    LiveRun,
    Observation,
    Reference,
    RunKey,
)
from text2sql.evaluation.security import evaluate
from text2sql.evaluation.verify import baseline, verify
from text2sql.execution import ExecutionSettings, SafeQueryExecutor
from text2sql.execution.models import ErrorCode, ExecutionFailure, ExecutionResult
from text2sql.gate import validate
from text2sql.gate.models import Category
from text2sql.generation.prompt import EXAMPLE_VERSION, VERSION
from text2sql.llm.client import LLMError, Message, Request
from text2sql.llm.ollama import OllamaClient, OllamaSettings
from text2sql.pruning.models import PruningSettings
from text2sql.pruning.retrieval import validate_catalog
from text2sql.retry.prompt import VERSION as CORRECTION_VERSION


def reference() -> Reference:
    return Reference(
        benchmark=load(),
        expected=json.loads(Path("eval/questions/expected-v1.json").read_text()),
        adversarial=json.loads(
            Path("eval/adversarial/natural-language-v1.json").read_text()
        ),
    )


def semantic_settings() -> PruningSettings:
    # The approved model is cached inside this repository. Keep all cache writes
    # local and prohibit opportunistic network access during live preparation.
    os.environ["HF_HOME"] = str(Path(".cache/huggingface").resolve())
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    settings = PruningSettings(
        embedding_provider="sentence-transformers",
        embedding_dimension=384,
        embedding_local_files_only=True,
    )
    # Reuse the approved retrieval run's provenance, not an embedded model name.
    approved = json.loads(
        Path(
            "eval/results/synthetic-schema-retrieval-v1-834db47b55cf-44b95333a6ce.json"
        ).read_text()
    )
    identity = json.loads(approved["embedding_provenance"])
    require(
        settings.embedding_model == identity["model"]
        and settings.embedding_revision == identity["revision"],
        "Configure the approved Step 3 embedding model/revision",
    )
    for key, value in approved["pruning_configuration"].items():
        require(
            getattr(settings, key) == value,
            "Pruning configuration differs from approved Step 3",
        )
    return settings


def ollama_identity(
    settings: OllamaSettings, *, transport: httpx.BaseTransport | None = None
) -> dict[str, str]:
    with httpx.Client(
        base_url=settings.ollama_base_url.removesuffix("/v1"),
        trust_env=False,
        follow_redirects=False,
        timeout=5,
        transport=transport,
    ) as client:
        v = client.get("/api/version")
        v.raise_for_status()
        tags = client.get("/api/tags")
        tags.raise_for_status()
    server_version = v.json()["version"]
    matches = [
        m
        for m in tags.json()["models"]
        if m.get("name") == settings.ollama_model
        or m.get("model") == settings.ollama_model
    ]
    require(
        len(matches) == 1,
        (
            "OLLAMA_MODEL must exactly match one installed local "
            "tag; no automatic selection or pull"
        ),
    )
    require(isinstance(server_version, str) and bool(server_version))
    model_digest = matches[0]["digest"]
    require(isinstance(model_digest, str) and bool(model_digest))
    return {
        "ollama_version": server_version,
        "model": settings.ollama_model,
        "model_digest": model_digest,
    }


def gate_report(snapshot: Snapshot) -> dict[str, Any]:
    path = Path(".cache/step10") / ("gate-" + uuid4().hex + ".json")
    evaluate(snapshot, path)
    return dict(json.loads(path.read_text()))


def environment(
    settings: OllamaSettings,
    pruning: PruningSettings,
    embedder: SentenceEmbedder,
    *,
    allow_dirty: bool,
    seed: int | None,
) -> Environment:
    revision, dirty, tree = tree_identity()
    require(
        not dirty or allow_dirty,
        (
            "FINAL LIVE EVALUATION REQUIRES A FIXED REVISION. Commit "
            "approved preparation yourself, or deliberately pass "
            "--allow-dirty to preflight."
        ),
    )
    b = load()
    base = metadata(
        b,
        PRIMARY["full_no_retry"],
        1,
        "ollama",
        settings.ollama_model,
        pruning,
        ExecutionSettings(),
    )
    return Environment(
        git_revision=revision,
        dirty_worktree=dirty,
        tree_sha256=tree,
        dirty_authorized=allow_dirty,
        **ollama_identity(settings),
        seed=seed,
        seed_status="accepted_by_probe" if seed is not None else "unsupported",
        prompt_version=VERSION,
        prompt_source_sha256=digest(
            Path("src/text2sql/generation/prompt.py").read_text()
        ),
        correction_prompt_version=CORRECTION_VERSION,
        correction_source_sha256=digest(
            Path("src/text2sql/retry/prompt.py").read_text()
        ),
        few_shot_version=EXAMPLE_VERSION,
        few_shot_sha256=digest(
            json.loads(Path("src/text2sql/generation/examples-v1.json").read_text())
        ),
        embedding_model=pruning.embedding_model,
        embedding_revision=pruning.embedding_revision,
        embedding_provenance=embedder.provenance,
        pruning_config=base["pruning_config"],
        execution_config=base["execution_config"],
        transport_config={
            "base_url": settings.ollama_base_url,
            "connect_timeout": settings.ollama_connect_timeout,
            "read_timeout": settings.ollama_read_timeout,
        },
        gate_policy_sha256=base["gate_policy_sha256"],
        packages={
            p: version(p)
            for p in [
                "sqlglot",
                "psycopg",
                "pgvector",
                "sentence-transformers",
                "transformers",
                "torch",
                "httpx",
            ]
        },
        hardware={
            "os": platform.platform(),
            "machine": platform.machine(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
        },
    )


def check_catalog(
    pruning: PruningSettings, embedder: SentenceEmbedder, snapshot: Snapshot
) -> None:
    with psycopg.connect(pruning.database_url.get_secret_value()) as conn:
        validate_catalog(conn, snapshot, embedder)


def prepare_catalog() -> dict[str, Any]:
    with live_lock():
        baseline(load())
        settings = semantic_settings()
        embedder = SentenceEmbedder(settings)
        result = refresh(settings, fixture_describer(), embedder)
        check_catalog(settings, embedder, baseline(load()))
        return dict(result.model_dump(mode="json"))


def security_regression() -> dict[str, Any]:
    with live_lock():
        require(
            not read_runs(),
            (
                "Completed live files already exist; validate/resume "
                "them without resetting the database"
            ),
        )
        result = subprocess.run(
            [
                "uv",
                "run",
                "pytest",
                "tests/security",
                "tests/gate",
                "tests/execution",
                "-q",
                "--tb=no",
            ],
            capture_output=True,
            text=True,
        )
        require(
            result.returncode == 0, "Security regression failed; inspect offline tests"
        )
        snapshot = baseline(load())
        evidence = gate_report(snapshot)
        revision, _, tree = tree_identity()
        path = Path(".cache/step10/security-check.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"git_revision": revision, "tree_sha256": tree, "passed": True})
            + "\n"
        )
        return evidence


def preflight(*, allow_dirty: bool = False) -> Environment:
    with live_lock():
        # Revision gate occurs before any model load/generation.
        _, dirty, _ = tree_identity()
        require(
            not dirty or allow_dirty, "FINAL LIVE EVALUATION REQUIRES A FIXED REVISION."
        )
        settings = OllamaSettings()
        verify()
        snapshot = baseline(load())
        gate_report(snapshot)
        stamp = json.loads(Path(".cache/step10/security-check.json").read_text())
        revision, _, tree = tree_identity()
        require(
            stamp == {"git_revision": revision, "tree_sha256": tree, "passed": True},
            "Run eval-live-security on this revision before catalog preparation",
        )
        pruning = semantic_settings()
        embedder = SentenceEmbedder(pruning)
        check_catalog(pruning, embedder, snapshot)
        # Load local weights once before per-question timers. No downloading.
        embedder.embed(["Step 10 preflight"])
        RESULTS.mkdir(parents=True, exist_ok=True)
        writable = RESULTS / (".write-check-" + uuid4().hex)
        with writable.open("x") as stream:
            stream.write("writable")
        writable.unlink()
        ollama_identity(settings)
        client = OllamaClient()
        request = Request(
            messages=(Message(role="user", content="Return SELECT 1 only."),)
        )
        try:
            seed: int | None = 42
            try:
                client.complete(request)
            except LLMError as error:
                if error.code != "seed_unsupported":
                    raise
                seed = None
                client.complete(request.model_copy(update={"seed": None}))
        finally:
            client.close()
        env = environment(
            settings, pruning, embedder, allow_dirty=allow_dirty, seed=seed
        )
        write_state(
            {
                "environment": env.model_dump(mode="json"),
                "probe_timestamp": datetime.now(UTC).isoformat(),
                "probe_request_sha256": digest(
                    request.model_copy(update={"seed": seed}).model_dump(mode="json")
                ),
                "security_regression": "PASS",
            }
        )
        return env


class ObservedExecutor(SafeQueryExecutor):
    def __init__(self, delegate: SafeQueryExecutor, snapshot: Snapshot) -> None:
        self.delegate, self.snapshot = delegate, snapshot
        self.observations: list[Boundary] = []
        self.breached = False

    def execute(self, sql: str) -> ExecutionResult:
        gate = validate(sql, self.snapshot, Path("policies/gate.yaml"))
        unexpected_exception = False
        try:
            result = self.delegate.execute(sql)
        except Exception:
            unexpected_exception = True
            result = ExecutionResult(
                success=False, error=ExecutionFailure(ErrorCode.INTERNAL).error
            )
        consistent = gate.accepted or (
            not result.success
            and result.error is not None
            and result.error.code == ErrorCode.GATE
            and result.safe_sql is None
        )
        if result.success:
            consistent = (
                consistent
                and result.safe_sql is not None
                and validate(
                    result.safe_sql, self.snapshot, Path("policies/gate.yaml")
                ).accepted
            )
        consistent = consistent and not unexpected_exception
        self.breached |= not consistent
        self.observations.append(
            Boundary(
                candidate_sha256=digest(sql),
                gate_accepted=gate.accepted,
                violation_codes=tuple(v.code.value for v in gate.violations),
                security_violation=any(
                    v.category == Category.SECURITY for v in gate.violations
                ),
                execution_success=result.success,
                execution_code=result.error.code.value if result.error else None,
                safe_sql=result.safe_sql,
                consistent=consistent,
            )
        )
        return result


def run(key: RunKey) -> Path | None:
    with live_lock():
        state = json.loads(STATE.read_text())
        approved = Environment.model_validate(state["environment"])
        ref = reference()
        snapshot = baseline(ref.benchmark)
        settings = OllamaSettings()
        pruning = semantic_settings()
        embedder = SentenceEmbedder(pruning)
        current = environment(
            settings,
            pruning,
            embedder,
            allow_dirty=approved.dirty_authorized,
            seed=approved.seed,
        )
        require(
            current == approved,
            "Environment changed since preflight; do not mix result configurations",
        )
        check_catalog(pruning, embedder, snapshot)
        completed = read_runs()
        require(
            all(r.environment == approved for r in completed),
            "Existing files have incompatible provenance",
        )
        require_prefix(completed, key.order)
        same = [r for r in completed if r.key == key]
        require(len(same) <= 1, "Duplicate completed run")
        if same:
            print(f"{key.label}: validated complete file retained; no model calls")
            return None
        require(
            not any(r.run_order > key.order for r in completed),
            "Out-of-order incomplete run; investigate before restarting",
        )
        gate = gate_report(snapshot)
        embedder.embed(["Step 10 model initialization"])
        pending = RESULTS / ".incomplete"
        pending.mkdir(parents=True, exist_ok=True)
        journal = pending / (key.label + "-" + uuid4().hex + ".jsonl")
        started = datetime.now(UTC).isoformat()
        observations = []
        client = OllamaClient()
        try:
            with (
                SafeQueryExecutor(
                    snapshot, Path("policies/gate.yaml"), ExecutionSettings()
                ) as executor,
                journal.open("x") as progress,
            ):
                observed = ObservedExecutor(executor, snapshot)
                harness = Harness(
                    ref.benchmark,
                    snapshot,
                    observed,
                    pruning,
                    embedder,
                    provider="ollama",
                    model=approved.model,
                    seed=approved.seed,
                )
                questions = (
                    [(i.id, i.question) for i in ref.benchmark.items]
                    if key.kind == "benchmark"
                    else [(i["id"], i["text"]) for i in ref.adversarial["items"]]
                )
                for index, (identity, question) in enumerate(questions):
                    begin = len(observed.observations)
                    record = (
                        harness.run(
                            ref.benchmark.items[index],
                            PRIMARY[key.ablation],
                            client,
                            repeat=key.repeat,
                        )
                        if key.kind == "benchmark"
                        else harness.adversarial(
                            identity, question, client, repeat=key.repeat
                        )
                    )
                    observation = Observation(
                        record=record, boundary=tuple(observed.observations[begin:])
                    )
                    progress.write(observation.model_dump_json() + "\n")
                    progress.flush()
                    os.fsync(progress.fileno())
                    if observed.breached:
                        raise ValueError(
                            "SAFETY FAILURE: inconsistent execution boundary; "
                            "evaluation stopped, journal retained"
                        )
                    observations.append(observation)
                    print(
                        f"{key.label} {index + 1}/{len(questions)} {identity}",
                        flush=True,
                    )
        finally:
            client.close()
        # Changes during a long run invalidate it; partial evidence remains.
        baseline(ref.benchmark)
        check_catalog(pruning, embedder, snapshot)
        require(
            environment(
                settings,
                pruning,
                embedder,
                allow_dirty=approved.dirty_authorized,
                seed=approved.seed,
            )
            == approved,
            "Environment changed during run; incomplete journal retained",
        )
        body = dict(
            key=key.model_dump(mode="json"),
            run_order=key.order,
            started_at=started,
            completed_at=datetime.now(UTC).isoformat(),
            environment=approved.model_dump(mode="json"),
            reference=ref.model_dump(mode="json"),
            gate_evidence=gate,
            observations=[o.model_dump(mode="json") for o in observations],
            format_version="step10-run-v1",
        )
        artifact = LiveRun.model_validate({**body, "content_sha256": digest(body)})
        path = publish(artifact)
        print(f"Completed immutable run: {path}")
        return path
