"""Opt-in local container probe; mock Gemini, real gate/execution, no model weights.

Run only against an isolated copy of the loopback project database. The online
quota schema is cleared; business/catalog/audit data are preserved.
"""

import json
import os
import resource
import sys
from pathlib import Path
from time import perf_counter
from uuid import uuid4


def mark(stage: str, start: float) -> None:
    print(
        json.dumps(
            {
                "stage": stage,
                "rss_peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "cgroup_bytes": int(Path("/sys/fs/cgroup/memory.current").read_text()),
                "cgroup_peak_bytes": int(
                    Path("/sys/fs/cgroup/memory.peak").read_text()
                ),
                "elapsed_seconds": perf_counter() - start,
                "torch_loaded": "torch" in sys.modules,
            }
        ),
        flush=True,
    )


def main() -> None:
    start = perf_counter()
    import httpx
    import psycopg

    from scripts.neon_prepare import inspect, verify_role
    from text2sql.api.models import ApiSettings
    from text2sql.api.service import query
    from text2sql.config import Settings
    from text2sql.llm.gemini import GeminiClient
    from text2sql.online.app import app
    from text2sql.online.quota import Quota
    from text2sql.online.runtime import FullRuntime, budget_factory
    from text2sql.seed.load import SetupSettings

    assert app is not None
    mark("Online FastAPI startup/import", start)
    settings = SetupSettings()  # Enforces loopback, fixed database and role names.
    with psycopg.connect(settings.bootstrap_database_url.get_secret_value()) as conn:
        conn.execute("DROP SCHEMA IF EXISTS online CASCADE")
        conn.execute(Path("deploy/online/quota.sql").read_text())
        database = inspect(conn)
        for role in ("text2sql_app", "text2sql_query"):
            verify_role(conn, role)
    mark("Database, fingerprints and grants verified", start)
    print("DATABASE:" + json.dumps(database), flush=True)
    os.environ["GEMINI_API_KEY"] = "offline-probe-only"
    os.environ["GEMINI_MODEL"] = "offline-fixture"
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "STOP",
                        "content": {
                            "role": "model",
                            "parts": [
                                {"text": "SELECT count(*) FROM business.customers"}
                            ],
                        },
                    }
                ]
            },
        )

    provider = GeminiClient(transport=httpx.MockTransport(handler))
    quota = Quota(Settings(database_url=settings.database_url))
    owner = uuid4()
    quota.submission("probe")
    quota.begin("probe-token", owner)
    runtime = FullRuntime(
        Settings(database_url=settings.database_url),
        configured=ApiSettings(
            database_url=settings.database_url, llm_provider="gemini"
        ),
        client_factory=budget_factory(lambda: provider, quota, owner),
    )
    runtime.ready()
    mark("Readiness, catalog, query role, audit and quota available", start)
    result = query(runtime, "How many customers?", owner)
    assert result.rows == ((120,),)
    quota.finish(owner)
    provider.close()
    mark("Full-schema mocked Gemini, real gate, execution and audit", start)
    assert calls == 1
    assert not any(
        m in sys.modules for m in ("torch", "sentence_transformers", "transformers")
    )
    print(
        "RESULT:"
        + json.dumps({"mock_calls": calls, "real_calls": 0, "no_ml_imports": True}),
        flush=True,
    )


if __name__ == "__main__":
    main()
