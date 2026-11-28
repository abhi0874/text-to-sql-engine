"""Synchronous, bounded coordination of generation and the public safe executor."""

from collections.abc import Callable

from text2sql.execution import SafeQueryExecutor
from text2sql.execution.models import ErrorCode, ExecutionFailure, ExecutionResult
from text2sql.generation.generator import generate
from text2sql.generation.models import (
    GenerationError,
    GenerationRequest,
    GenerationResult,
)
from text2sql.generation.response import extract
from text2sql.llm.client import LLMClient, LLMError, Request
from text2sql.retry import prompt
from text2sql.retry.models import (
    Attempt,
    Category,
    Failure,
    GenerationCode,
    PromptProvenance,
    RetryConfig,
    RunResult,
    Status,
)
from text2sql.retry.policy import classify, feedback_for, sanitized_failure

Generator = Callable[[GenerationRequest, LLMClient], GenerationResult]


class ExecutionGuidedRunner:
    def __init__(
        self,
        client: LLMClient,
        executor: SafeQueryExecutor,
        config: RetryConfig | None = None,
        *,
        generator: Generator = generate,
    ) -> None:
        self._client = client
        self._executor = executor
        self._config = RetryConfig.model_validate(
            (config or RetryConfig()).model_dump()
        )
        self._generate = generator

    def run(self, request: GenerationRequest) -> RunResult:
        attempts: list[Attempt] = []
        correction: tuple[Request, PromptProvenance] | None = None
        status = Status.STOPPED
        for index in range(self._config.max_retries + 1):
            generation = None
            execution = None
            failure = None
            try:
                if correction is None:
                    generation = self._generate(request, self._client)
                else:
                    completion = self._client.complete(correction[0])
                    generation = GenerationResult(
                        question=request.question,
                        candidate_sql=extract(completion.text),
                        raw_response=completion.text,
                        completion=completion,
                        prompt_version=correction[1].version,
                        prompt_sha256=correction[1].sha256,
                    )
            except (GenerationError, LLMError) as error:
                provider = (
                    isinstance(error, LLMError) or error.code == "provider_failure"
                )
                failure = Failure(
                    code=GenerationCode.PROVIDER if provider else GenerationCode.OUTPUT,
                    category=Category.INFRASTRUCTURE if provider else Category.INTERNAL,
                )
            except Exception:
                failure = Failure(
                    code=GenerationCode.INTERNAL, category=Category.INTERNAL
                )
            if generation is not None:
                try:
                    execution = self._executor.execute(generation.candidate_sql)
                    failure = classify(execution)
                    if failure is not None:
                        execution = sanitized_failure(execution)
                except Exception:
                    execution = ExecutionResult(
                        success=False,
                        error=ExecutionFailure(ErrorCode.INTERNAL).error,
                    )
                    failure = Failure(
                        code=ErrorCode.INTERNAL, category=Category.INTERNAL
                    )
            retry_allowed = failure is not None and feedback_for(failure) is not None
            correction = None
            if retry_allowed and index < self._config.max_retries:
                assert generation is not None and failure is not None
                correction = prompt.build(request, generation.candidate_sql, failure)
            attempts.append(
                Attempt(
                    attempt_index=index,
                    generation=generation,
                    execution=execution,
                    failure=failure,
                    retry_allowed=retry_allowed,
                    correction=correction[1] if correction else None,
                )
            )
            if correction is not None:
                continue
            if failure is None:
                status = Status.SUCCESS
            elif failure.category == Category.SECURITY:
                status = Status.SECURITY
            elif failure.code == GenerationCode.PROVIDER:
                status = Status.PROVIDER
            elif retry_allowed:
                status = Status.EXHAUSTED
            break
        return RunResult(
            question=request.question,
            status=status,
            attempts=tuple(attempts),
            max_retries=self._config.max_retries,
        )
