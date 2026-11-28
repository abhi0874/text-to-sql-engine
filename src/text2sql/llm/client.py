"""Shared provider-neutral completion contract."""

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class Request(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    messages: tuple[Message, ...] = Field(min_length=1)
    temperature: float = Field(default=0, ge=0, le=2, allow_inf_nan=False)
    seed: int | None = 42


class Response(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    text: str = Field(min_length=1)
    provider: str
    model: str
    temperature: float
    seed: int | None
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)


class LLMError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__("LLM request failed: " + code)


class LLMClient(Protocol):
    def complete(self, request: Request) -> Response: ...
