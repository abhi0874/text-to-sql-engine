from text2sql.generation.models import (
    GenerationError,
    GenerationRequest,
    GenerationResult,
)
from text2sql.generation.prompt import VERSION, build
from text2sql.generation.response import extract
from text2sql.llm.client import LLMClient, LLMError


def generate(request: GenerationRequest, client: LLMClient) -> GenerationResult:
    prompt, digest = build(request)
    try:
        response = client.complete(prompt)
    except LLMError:
        raise GenerationError("provider_failure") from None
    return GenerationResult(
        question=request.question,
        candidate_sql=extract(response.text),
        raw_response=response.text,
        completion=response,
        prompt_version=VERSION,
        prompt_sha256=digest,
    )
