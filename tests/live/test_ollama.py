import os

import pytest

from text2sql.llm.client import LLMError, Message, Request
from text2sql.llm.ollama import OllamaClient

pytestmark = pytest.mark.live_llm


def test_live_completion() -> None:
    if not os.environ.get("OLLAMA_MODEL"):
        pytest.skip(
            "OLLAMA_MODEL is not configured; set it to the exact tag from ollama list."
        )
    client = OllamaClient()
    try:
        try:
            result = client.complete(
                Request(
                    messages=(Message(role="user", content="Return SELECT 1 only."),)
                )
            )
        except LLMError as error:
            if error.code == "unavailable":
                pytest.skip("Local Ollama server unavailable")
            raise
        assert result.text.strip()
        print(result.provider, result.model, result.temperature, result.seed)
    finally:
        client.close()
