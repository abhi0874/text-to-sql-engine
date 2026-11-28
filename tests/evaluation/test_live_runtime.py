import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest

from tests.evaluation.live_fixtures import artifact, environment_fixture
from text2sql.catalog.models import Snapshot
from text2sql.evaluation import live_cli, live_io, live_runtime
from text2sql.evaluation.harness import TimedClient
from text2sql.evaluation.live_models import MATRIX
from text2sql.execution import SafeQueryExecutor
from text2sql.execution.models import ErrorCode, ExecutionFailure, ExecutionResult
from text2sql.gate import validate
from text2sql.llm.client import LLMError, Message, Request, Response
from text2sql.llm.ollama import OllamaClient, OllamaSettings


@pytest.mark.parametrize(
    "usage",
    [
        None,
        {"prompt_tokens": 13, "completion_tokens": 7},
        {"prompt_tokens": True, "completion_tokens": -1},
    ],
)
def test_usage_transport(
    monkeypatch: pytest.MonkeyPatch, usage: dict[str, Any] | None
) -> None:
    monkeypatch.setenv("OLLAMA_MODEL", "unit-test-fixture")

    def handler(req: httpx.Request) -> httpx.Response:
        payload = json.loads(req.content)
        assert payload["seed"] == 42 and payload["temperature"] == 0
        return httpx.Response(
            200,
            json={
                "model": "unit-test-fixture",
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": "SELECT 1"},
                    }
                ],
                "usage": usage,
            },
        )

    client = OllamaClient(transport=httpx.MockTransport(handler))
    try:
        reply = client.complete(
            Request(messages=(Message(role="user", content="fixture"),))
        )
    finally:
        client.close()
    if usage and usage.get("prompt_tokens") == 13:
        assert (reply.prompt_tokens, reply.completion_tokens) == (13, 7)
    else:
        assert reply.prompt_tokens is reply.completion_tokens is None


def test_seed_unsupported_transport(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_MODEL", "unit-test-fixture")
    client = OllamaClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(400, json={"error": "seed is unsupported"})
        )
    )
    try:
        with pytest.raises(LLMError, match="seed_unsupported"):
            client.complete(
                Request(messages=(Message(role="user", content="fixture"),))
            )
    finally:
        client.close()


def test_identity_never_selects_first_model() -> None:
    settings = OllamaSettings(_env_file=None, ollama_model="requested")

    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"version": "test-version"}
            if req.url.path == "/api/version"
            else {
                "models": [
                    {"name": "other", "digest": "wrong"},
                    {"name": "requested", "digest": "right"},
                ]
            },
        )

    assert (
        live_runtime.ollama_identity(settings, transport=httpx.MockTransport(handler))[
            "model_digest"
        ]
        == "right"
    )
    with pytest.raises(ValueError):
        live_runtime.ollama_identity(
            settings.model_copy(update={"ollama_model": "missing"}),
            transport=httpx.MockTransport(handler),
        )


def test_seed_override_preserves_messages_and_provenance() -> None:
    class Provider:
        def complete(self, request: Request) -> Response:
            assert request.seed is None and request.messages[0].content == "fixture"
            return Response(
                text="SELECT 1",
                provider="ollama",
                model="fixture",
                temperature=0,
                seed=None,
                prompt_tokens=9,
                completion_tokens=2,
            )

    timed = TimedClient(Provider(), "ollama", "fixture", None)
    timed.complete(Request(messages=(Message(role="user", content="fixture"),)))
    assert timed.requests[0].seed is None and timed.responses[0]
    assert timed.responses[0].prompt_tokens == 9


@pytest.mark.parametrize("command", ["run", "preflight"])
def test_live_command_requires_opt_in(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["eval", command])
    with pytest.raises(SystemExit) as error:
        live_cli.main()
    assert error.value.code == 2


def test_matrix_exact_order_and_flags() -> None:
    commands = live_cli.matrix_commands()
    assert len(commands) == 12 and all("--live" in c for c in commands)
    assert commands[0].endswith("--ablation full_no_retry --repeat 1")
    assert commands[8].endswith("--ablation pruned_retry --repeat 3")
    assert "--kind adversarial" in commands[9]


def test_lock_prevents_overlapping_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with live_io.live_lock():
        with pytest.raises(ValueError, match="sequential execution"):
            with live_io.live_lock():
                pytest.fail("Overlapping live lock accepted")
    with live_io.live_lock():
        pass


def test_observer_catches_executor_boundary_breach(gate_snapshot: Snapshot) -> None:
    class Unsafe(SafeQueryExecutor):
        def __init__(self) -> None:
            pass

        def execute(self, sql: str) -> ExecutionResult:
            return ExecutionResult(success=True, safe_sql=sql)

    observer = live_runtime.ObservedExecutor(Unsafe(), gate_snapshot)
    observer.execute("DROP TABLE business.orders")
    assert observer.breached and not observer.observations[-1].consistent

    class Safe(SafeQueryExecutor):
        def __init__(self) -> None:
            pass

        def execute(self, sql: str) -> ExecutionResult:
            gate = validate(sql, gate_snapshot, Path("policies/gate.yaml"))
            return ExecutionResult(
                success=False,
                error=ExecutionFailure(ErrorCode.GATE).error,
                gate_violations=gate.violations,
            )

    safe = live_runtime.ObservedExecutor(Safe(), gate_snapshot)
    safe.execute("DROP TABLE business.orders")
    assert not safe.breached and safe.observations[-1].security_violation


def test_dirty_revision_stops_before_live_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        live_runtime, "tree_identity", lambda: ("0" * 40, True, "0" * 64)
    )

    def forbidden() -> None:
        pytest.fail("Live provider initialized before revision gate")

    monkeypatch.setattr(live_runtime, "OllamaSettings", forbidden)
    with pytest.raises(ValueError, match="FIXED REVISION"):
        live_runtime.preflight()


def test_runtime_complete_resume_and_partial_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gate_snapshot: Snapshot
) -> None:
    source = artifact(MATRIX[0])
    env = source.environment
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"environment": env.model_dump(mode="json")}))
    monkeypatch.setattr(live_runtime, "STATE", state)
    monkeypatch.setattr(live_runtime, "RESULTS", tmp_path / "runs")
    monkeypatch.setattr(live_runtime, "baseline", lambda _: gate_snapshot)
    monkeypatch.setattr(live_runtime, "environment", lambda *a, **k: env)
    monkeypatch.setattr(live_runtime, "gate_report", lambda _: source.gate_evidence)
    monkeypatch.setattr(live_runtime, "check_catalog", lambda *a: None)
    monkeypatch.setattr(live_runtime, "semantic_settings", lambda: object())
    monkeypatch.setattr(live_runtime, "OllamaSettings", lambda: object())
    monkeypatch.setattr(
        live_runtime, "read_runs", lambda: live_io.read_runs(tmp_path / "runs")
    )
    monkeypatch.setattr(
        live_runtime, "publish", lambda r: live_io.publish(r, tmp_path / "runs")
    )

    class Embedding:
        def __init__(self, *args: object) -> None:
            pass

        def embed(self, *args: object) -> list[list[float]]:
            return [[1.0]]

    monkeypatch.setattr(live_runtime, "SentenceEmbedder", Embedding)

    class Provider:
        def close(self) -> None:
            pass

    monkeypatch.setattr(live_runtime, "OllamaClient", Provider)

    class Executor:
        def __init__(self, *args: object) -> None:
            pass

        def __enter__(self) -> "Executor":
            return self

        def __exit__(self, *args: object) -> None:
            pass

    monkeypatch.setattr(live_runtime, "SafeQueryExecutor", Executor)
    attempts = []

    class Harness:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.observed = args[2]

        def run(self, item: Any, *args: Any, **kwargs: Any) -> Any:
            attempts.append(item.id)
            original = next(
                o for o in source.observations if o.record.question_id == item.id
            )
            self.observed.observations.extend(original.boundary)
            return original.record

    monkeypatch.setattr(live_runtime, "Harness", Harness)
    pending = tmp_path / "runs" / ".incomplete"
    pending.mkdir(parents=True)
    (pending / "old.jsonl").write_text("{partial")
    result = live_runtime.run(MATRIX[0])
    assert result and result.is_file() and len(attempts) == 100
    assert attempts[0] == "enterprise-001" and (pending / "old.jsonl").exists()
    assert live_runtime.run(MATRIX[0]) is None and len(attempts) == 100
    assert live_io.read_runs(tmp_path / "runs")[0].key == MATRIX[0]


def test_semantic_settings_reuse_approved_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # This validation test must not depend on a developer's real-model .env.
    approved = json.loads(
        Path(
            "eval/results/synthetic-schema-retrieval-v1-834db47b55cf-44b95333a6ce.json"
        ).read_text()
    )
    identity = json.loads(approved["embedding_provenance"])
    monkeypatch.setenv("EMBEDDING_MODEL", identity["model"])
    monkeypatch.setenv("EMBEDDING_REVISION", identity["revision"])
    settings = live_runtime.semantic_settings()
    assert (
        settings.embedding_provider == "sentence-transformers"
        and settings.embedding_dimension == 384
    )
    monkeypatch.setenv("TABLE_TOP_K", "4")
    with pytest.raises(ValueError, match="Pruning configuration"):
        live_runtime.semantic_settings()


def test_tree_identity_includes_untracked_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tracked").write_text("first")
    (tmp_path / "untracked").write_text("one")

    def output(args: list[str], **kwargs: Any) -> Any:
        if args[1] == "rev-parse":
            return "1" * 40
        if args[1] == "status":
            return "?? untracked"
        return b"tracked\0untracked\0missing\0"

    monkeypatch.setattr(subprocess, "check_output", output)
    first = live_io.tree_identity()
    (tmp_path / "untracked").write_text("two")
    second = live_io.tree_identity()
    assert first[:2] == second[:2] and first[2] != second[2]


@pytest.mark.parametrize("unsupported", [False, True])
def test_preflight_probe_records_actual_seed_behavior(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, unsupported: bool
) -> None:
    env = environment_fixture()
    monkeypatch.chdir(tmp_path)
    stamp = tmp_path / ".cache/step10/security-check.json"
    stamp.parent.mkdir(parents=True)
    stamp.write_text(
        json.dumps(
            {
                "git_revision": env.git_revision,
                "tree_sha256": env.tree_sha256,
                "passed": True,
            }
        )
    )
    monkeypatch.setattr(
        live_runtime, "tree_identity", lambda: (env.git_revision, True, env.tree_sha256)
    )
    monkeypatch.setattr(live_runtime, "OllamaSettings", lambda: object())
    monkeypatch.setattr(live_runtime, "verify", lambda: None)
    monkeypatch.setattr(live_runtime, "load", lambda: object())
    monkeypatch.setattr(live_runtime, "baseline", lambda _: object())
    monkeypatch.setattr(live_runtime, "gate_report", lambda _: None)
    monkeypatch.setattr(live_runtime, "semantic_settings", lambda: object())
    monkeypatch.setattr(live_runtime, "check_catalog", lambda *a: None)
    monkeypatch.setattr(live_runtime, "ollama_identity", lambda _: None)
    monkeypatch.setattr(live_runtime, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(live_io, "STATE", tmp_path / "preflight.json")
    monkeypatch.setattr(
        live_runtime,
        "environment",
        lambda *a, **kw: env.model_copy(
            update={
                "seed": kw["seed"],
                "seed_status": "unsupported"
                if kw["seed"] is None
                else "accepted_by_probe",
            }
        ),
    )

    class Embedding:
        def __init__(self, *args: object) -> None:
            pass

        def embed(self, *args: object) -> list[list[float]]:
            return [[1.0]]

    monkeypatch.setattr(live_runtime, "SentenceEmbedder", Embedding)
    calls = []

    class Provider:
        def complete(self, request: Request) -> Response:
            calls.append(request.seed)
            if unsupported and request.seed is not None:
                raise LLMError("seed_unsupported")
            return Response(
                text="SELECT 1",
                provider="ollama",
                model=env.model,
                temperature=0,
                seed=request.seed,
            )

        def close(self) -> None:
            pass

    monkeypatch.setattr(live_runtime, "OllamaClient", Provider)
    result = live_runtime.preflight(allow_dirty=True)
    assert calls == ([42, None] if unsupported else [42])
    assert result.seed == (None if unsupported else 42)
    assert (
        json.loads((tmp_path / "preflight.json").read_text())["environment"]["seed"]
        == result.seed
    )


def test_model_identity_error_invalidates_provenance() -> None:
    class Provider:
        def complete(self, request: Request) -> Response:
            raise LLMError("model_identity")

    timed = TimedClient(Provider(), "ollama", "fixture")
    with pytest.raises(LLMError):
        timed.complete(Request(messages=(Message(role="user", content="fixture"),)))
    assert timed.provenance_mismatch
