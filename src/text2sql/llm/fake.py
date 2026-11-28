"""Explicit ordered responses; exhaustion never falls back to a real provider."""

from text2sql.llm.client import LLMError, Request, Response


class FakeClient:
    def __init__(self, responses: list[str]) -> None:
        self._responses = tuple(responses)
        self.history: list[Request] = []

    def complete(self, request: Request) -> Response:
        index = len(self.history)
        self.history.append(request)
        if index >= len(self._responses) or not self._responses[index].strip():
            raise LLMError("missing_fixture")
        return Response(
            text=self._responses[index],
            provider="fake",
            model="scripted-fixture",
            temperature=request.temperature,
            seed=request.seed,
        )
