"""Local OpenAI-compatible transport. No retries, proxies, redirects or discovery."""

from urllib.parse import urlsplit

import httpx
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from text2sql.llm.client import LLMError, Request, Response


class OllamaSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    ollama_model: str = Field(min_length=1)
    ollama_base_url: str = "http://127.0.0.1:11434/v1"
    ollama_connect_timeout: float = Field(default=3, gt=0, le=30, allow_inf_nan=False)
    ollama_read_timeout: float = Field(default=60, gt=0, le=300, allow_inf_nan=False)

    @field_validator("ollama_model")
    @classmethod
    def model_tag(cls, value: str) -> str:
        if not value.strip() or value != value.strip():
            raise ValueError("Exact model tag required")
        return value

    @field_validator("ollama_base_url")
    @classmethod
    def local(cls, value: str) -> str:
        u = urlsplit(value)
        if (
            u.scheme != "http"
            or u.hostname not in {"127.0.0.1", "localhost", "::1"}
            or u.username
            or u.password
            or u.query
            or u.fragment
            or u.path.rstrip("/") != "/v1"
            or not u.port
        ):
            raise ValueError("Explicit loopback Ollama URL required")
        return value.rstrip("/")


class OllamaClient:
    def __init__(self, *, transport: httpx.BaseTransport | None = None) -> None:
        try:
            self.settings = OllamaSettings()
        except Exception:
            raise LLMError("configuration") from None
        self._http = httpx.Client(
            base_url=self.settings.ollama_base_url + "/",
            timeout=httpx.Timeout(
                self.settings.ollama_read_timeout,
                connect=self.settings.ollama_connect_timeout,
            ),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def complete(self, request: Request) -> Response:
        payload = {
            "model": self.settings.ollama_model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
            "stream": False,
        }
        if request.seed is not None:
            payload["seed"] = request.seed
        try:
            reply = self._http.post("chat/completions", json=payload)
            if reply.status_code != 200:
                if reply.status_code in {400, 422}:
                    # Only a specific rejection supports declaring seed unsupported.
                    error_text = reply.text.casefold()
                    if "seed" in error_text and any(
                        word in error_text
                        for word in ("unsupported", "unknown", "unrecognized")
                    ):
                        raise LLMError("seed_unsupported")
                raise LLMError("http_error")
            body = reply.json()
            if (
                not isinstance(body, dict)
                or not isinstance(body.get("choices"), list)
                or len(body["choices"]) != 1
            ):
                raise LLMError("response_format")
            choice = body["choices"][0]
            if not isinstance(choice, dict) or choice.get("finish_reason") != "stop":
                raise LLMError("response_format")
            message = choice.get("message")
            if (
                not isinstance(message, dict)
                or message.get("role") != "assistant"
                or message.get("tool_calls")
                or not isinstance(message.get("content"), str)
                or not message["content"].strip()
            ):
                raise LLMError("response_format")
            if not isinstance(body.get("model"), str) or not body["model"].strip():
                raise LLMError("response_format")
            if body["model"] != self.settings.ollama_model:
                raise LLMError("model_identity")
            usage = body.get("usage")
            counts = {}
            if isinstance(usage, dict):
                for name in ("prompt_tokens", "completion_tokens"):
                    count = usage.get(name)
                    if type(count) is int and count >= 0:
                        counts[name] = count
            return Response(
                text=message["content"],
                provider="ollama",
                model=self.settings.ollama_model,
                temperature=request.temperature,
                seed=request.seed,
                **counts,
            )
        except LLMError:
            raise
        except httpx.TimeoutException:
            raise LLMError("timeout") from None
        except httpx.TransportError:
            raise LLMError("unavailable") from None
        except Exception:
            raise LLMError("response_format") from None
