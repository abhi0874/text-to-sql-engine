import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi.testclient import TestClient

from tests.api.test_unit import mocked
from tests.generation.test_step6 import input_request
from tests.retry.test_unit import failure
from text2sql.api.app import create_app
from text2sql.api.models import ApiSettings
from text2sql.api.runtime import Runtime
from text2sql.config import Settings
from text2sql.execution import SafeQueryExecutor
from text2sql.llm.client import LLMClient, LLMError, Message, Request
from text2sql.llm.gemini import GeminiClient
from text2sql.retry import ExecutionGuidedRunner

KEY = "AIzaFAKE_SUPER_SECRET_VALUE"
REQUEST = Request(
    messages=(
        Message(role="system", content="Instructions"),
        Message(role="user", content="Question"),
    )
)
VALID = {
    "candidates": [
        {
            "finishReason": "STOP",
            "content": {"role": "model", "parts": [{"text": "SELECT 1"}]},
        }
    ],
    "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3},
}


@pytest.fixture(autouse=True)
def config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", "5")


@pytest.mark.parametrize("cap", [1, 2, 5, 20])
def test_exact_cap(cap: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", str(cap))
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=VALID)

    client = GeminiClient(transport=httpx.MockTransport(handler))
    shared: LLMClient = client
    for _ in range(cap):
        response = shared.complete(REQUEST)
        assert response.provider == "gemini" and response.model == "test-model"
        assert response.seed is None and response.temperature == 0
        assert response.prompt_tokens == 7 and response.completion_tokens == 3
    with pytest.raises(LLMError, match="provider_request_limit_exceeded"):
        shared.complete(REQUEST)
    assert len(requests) == cap
    body = json.loads(requests[0].content)
    assert body["systemInstruction"]["parts"][0]["text"] == "Instructions"
    assert body["contents"][0]["parts"][0]["text"] == "Question"
    assert "seed" not in body["generationConfig"]
    assert requests[0].url.host == "generativelanguage.googleapis.com"
    client.close()


@pytest.mark.parametrize("value", ["-1", "0", "21", "100000", "true", "2.5", "nan", ""])
def test_invalid_cap(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", value)
    with pytest.raises(LLMError, match="provider_configuration_error"):
        GeminiClient()


@pytest.mark.parametrize("name", ["GEMINI_API_KEY", "GEMINI_MODEL"])
def test_missing_config(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(name)
    with pytest.raises(LLMError, match="provider_configuration_error") as error:
        GeminiClient()
    assert KEY not in repr(error.value)


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503, 302])
def test_errors_never_retry_or_leak(
    status: int, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", "1")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            status,
            json={"error": {"code": status, "message": KEY}},
            headers={"location": "https://example.invalid/"},
        )

    client = GeminiClient(transport=httpx.MockTransport(handler))
    with pytest.raises(LLMError) as error:
        client.complete(REQUEST)
    with pytest.raises(LLMError, match="provider_request_limit_exceeded"):
        client.complete(REQUEST)
    assert len(calls) == 1
    assert KEY not in str(error.value) + repr(client) + caplog.text
    client.close()


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"candidates": []},
        {"candidates": [{"finishReason": "SAFETY"}]},
        {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": ""}]}}
            ]
        },
        {
            "candidates": [
                {"finishReason": "STOP", "content": {"parts": [{"text": KEY}]}}
            ]
        },
        {
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {"parts": [{"functionCall": {"name": "f"}}]},
                }
            ]
        },
    ],
)
def test_invalid_response(body: dict[str, Any]) -> None:
    client = GeminiClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body))
    )
    with pytest.raises(LLMError, match="provider_response_invalid"):
        client.complete(REQUEST)
    client.close()


@pytest.mark.parametrize("error", [httpx.ReadTimeout(KEY), httpx.ConnectError(KEY)])
def test_transport_error(error: Exception) -> None:
    count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal count
        count += 1
        raise error

    client = GeminiClient(transport=httpx.MockTransport(handler))
    with pytest.raises(LLMError) as raised:
        client.complete(REQUEST)
    assert raised.value.code == (
        "provider_timeout"
        if isinstance(error, httpx.TimeoutException)
        else "provider_unavailable"
    )
    assert KEY not in str(raised.value)
    assert count == 1
    client.close()


def test_concurrent_and_retry_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", "2")
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=VALID)

    client = GeminiClient(transport=httpx.MockTransport(handler))
    executor = MagicMock(spec=SafeQueryExecutor)
    executor.execute.return_value = failure()
    result = ExecutionGuidedRunner(client, executor).run(input_request())
    assert len(calls) == 2 and not result.success
    client.close()
    calls.clear()
    client = GeminiClient(transport=httpx.MockTransport(handler))

    def call(_: int) -> bool:
        try:
            client.complete(REQUEST)
            return True
        except LLMError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(call, range(20))) == 2
    assert len(calls) == 2
    client.close()


def test_api_caches_provider_and_sanitizes(monkeypatch: pytest.MonkeyPatch) -> None:
    client = GeminiClient(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=VALID))
    )
    monkeypatch.setattr("text2sql.api.runtime.GeminiClient", lambda: client)
    runtime = Runtime(Settings(), configured=ApiSettings(llm_provider="gemini"))
    assert runtime._real_client() is runtime._real_client() is client
    runtime.close()
    with pytest.raises(LLMError, match="provider_unavailable"):
        client.complete(REQUEST)
    mocked_runtime, _, _ = mocked()
    mocked_runtime.run.side_effect = LLMError("provider_configuration_error")
    with TestClient(
        create_app(Settings(), runtime_factory=lambda _: mocked_runtime)
    ) as http:
        response = http.post("/v1/query", json={"question": "test"})
        assert response.status_code == 503 and KEY not in response.text
    assert KEY not in repr(mocked_runtime.audit.finish.call_args)


def test_offline_demo_without_gemini(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GEMINI_MODEL")

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("SDK must not be constructed")

    monkeypatch.setattr("google.genai.Client", forbidden)
    with TestClient(create_app()) as http:
        assert http.get("/demo").status_code == 200
        assert http.get("/v1/demo/sessions").status_code == 200


def test_default_real_transport_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    sockets = MagicMock(side_effect=AssertionError("Unexpected socket"))
    monkeypatch.setattr(socket.socket, "connect", sockets)
    guarded = httpx.HTTPTransport.handle_request
    calls: list[httpx.Request] = []

    def observe(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return guarded(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", observe)
    client = GeminiClient()
    with pytest.raises(LLMError, match="provider_unavailable"):
        client.complete(REQUEST)
    assert len(calls) == 1 and not sockets.called
    client.close()


@pytest.mark.parametrize("model", ["", "../model", " model", "https://other/model"])
def test_model_configuration(model: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MODEL", model)
    with pytest.raises(LLMError, match="provider_configuration_error"):
        GeminiClient()


def test_message_mapping_and_local_rejection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MAX_REQUESTS", "1")
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=VALID)

    client = GeminiClient(transport=httpx.MockTransport(handler))
    for messages in (
        (Message(role="system", content="only"),),
        (Message(role="user", content="u"), Message(role="system", content="late")),
    ):
        with pytest.raises(LLMError, match="provider_response_invalid"):
            client.complete(Request(messages=messages))
    result = client.complete(
        Request(
            messages=(
                Message(role="system", content="s"),
                Message(role="user", content="u"),
                Message(role="assistant", content="a"),
                Message(role="user", content="correction"),
            ),
            temperature=0.7,
        )
    )
    assert result.temperature == 0.7 and len(requests) == 1
    body = json.loads(requests[0].content)
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    client.close()
