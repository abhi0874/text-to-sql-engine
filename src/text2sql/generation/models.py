from pydantic import BaseModel, ConfigDict, Field

from text2sql.llm.client import Response
from text2sql.pruning.models import PrunedSchema


class GenerationRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    question: str = Field(min_length=1, max_length=10000)
    pruned_schema: PrunedSchema


class GenerationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    question: str
    candidate_sql: str
    raw_response: str
    completion: Response
    prompt_version: str
    prompt_sha256: str


class GenerationError(Exception):
    def __init__(self, code: str, raw_response: str | None = None) -> None:
        self.code = code
        self.raw_response = raw_response
        super().__init__("Generation failed: " + code)
