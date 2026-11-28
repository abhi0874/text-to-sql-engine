"""Opt-in Gemini Developer API adapter with a lifetime, non-refundable cap."""

import re
from threading import Lock

import httpx
from google import genai
from google.genai import types
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from text2sql.llm.client import LLMError, Request, Response


class GeminiSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    # Environment only: never implicitly read a credential file.
    gemini_api_key: SecretStr = Field(repr=False)
    gemini_model: str = Field(min_length=1)
    gemini_max_requests: int = Field(default=5, ge=1, le=20)
    gemini_timeout_seconds: float = Field(default=30, gt=0, le=120, allow_inf_nan=False)

    @field_validator("gemini_api_key")
    @classmethod
    def key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Explicit API key required")
        return value

    @field_validator("gemini_model")
    @classmethod
    def model(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", value):
            raise ValueError("Explicit model identifier required")
        return value

    @field_validator("gemini_max_requests", mode="before")
    @classmethod
    def cap(cls, value: object) -> object:
        if (
            type(value) is int
            or isinstance(value, str)
            and value.isascii()
            and value.isdigit()
        ):
            return value
        raise ValueError("Integer request cap required")


class GeminiClient:
    """One instance retains its budget across corrections and API requests.

    Failed or timed-out attempts consume a slot. Local validation occurs first.
    Seeds are omitted until support for the configured model is independently
    verified; responses explicitly report seed=None.
    """

    def __init__(self, *, transport: httpx.BaseTransport | None = None) -> None:
        self._lock = Lock()
        self._used = 0
        self._closed = False
        try:
            self._settings = GeminiSettings()
            self._http = httpx.Client(
                transport=transport,
                timeout=self._settings.gemini_timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            )
            self._sdk = genai.Client(
                enterprise=False,
                vertexai=False,
                api_key=self._settings.gemini_api_key.get_secret_value(),
                http_options=types.HttpOptions(
                    base_url="https://generativelanguage.googleapis.com",
                    api_version="v1beta",
                    timeout=int(self._settings.gemini_timeout_seconds * 1000),
                    retry_options=types.HttpRetryOptions(attempts=1),
                    httpx_client=self._http,
                ),
            )
        except Exception:
            raise LLMError("provider_configuration_error") from None

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._sdk.close()
            self._http.close()

    def complete(self, request: Request) -> Response:
        # Only leading system messages can be mapped without reordering intent.
        systems = []
        contents: list[types.Content] = []
        for message in request.messages:
            if message.role == "system":
                if contents:
                    raise LLMError("provider_response_invalid")
                systems.append(message.content)
            else:
                contents.append(
                    types.Content(
                        role="model" if message.role == "assistant" else "user",
                        parts=[types.Part(text=message.content)],
                    )
                )
        if not contents:
            raise LLMError("provider_response_invalid")
        config = types.GenerateContentConfig(
            system_instruction="\n\n".join(systems) or None,
            temperature=request.temperature,
            candidate_count=1,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(
                disable=True
            ),
        )
        # Serialize the entire call: cap checks cannot race, close cannot interrupt.
        with self._lock:
            if self._closed:
                raise LLMError("provider_unavailable")
            if self._used >= self._settings.gemini_max_requests:
                raise LLMError("provider_request_limit_exceeded")
            self._used += 1
            try:
                result = self._sdk.models.generate_content(
                    model=self._settings.gemini_model, contents=contents, config=config
                )
                if not result.candidates or len(result.candidates) != 1:
                    raise LLMError("provider_response_invalid")
                candidate = result.candidates[0]
                if (
                    candidate.finish_reason != types.FinishReason.STOP
                    or not candidate.content
                ):
                    raise LLMError("provider_response_invalid")
                parts = candidate.content.parts
                if not parts:
                    raise LLMError("provider_response_invalid")
                texts = []
                for part in parts:
                    if part.thought:
                        continue
                    if not part.text or part.function_call or part.inline_data:
                        raise LLMError("provider_response_invalid")
                    texts.append(part.text)
                text = "".join(texts)
                if (
                    not text.strip()
                    or self._settings.gemini_api_key.get_secret_value() in text
                ):
                    raise LLMError("provider_response_invalid")
                usage = result.usage_metadata
                return Response(
                    text=text,
                    provider="gemini",
                    model=self._settings.gemini_model,
                    temperature=request.temperature,
                    seed=None,
                    prompt_tokens=usage.prompt_token_count if usage else None,
                    completion_tokens=usage.candidates_token_count if usage else None,
                )
            except LLMError:
                raise
            except httpx.TimeoutException:
                raise LLMError("provider_timeout") from None
            except Exception:
                # Never format/log SDK exceptions, bodies, headers or request objects.
                raise LLMError("provider_unavailable") from None
