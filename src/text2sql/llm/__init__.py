"""Provider-neutral LLM interface; no transport constructed at import."""

from text2sql.llm.client import LLMClient, LLMError, Message, Request, Response

__all__ = ["LLMClient", "LLMError", "Message", "Request", "Response"]
