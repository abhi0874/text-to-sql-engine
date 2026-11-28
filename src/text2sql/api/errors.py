"""Fixed public failures; dependency exception messages are never serialized."""

from uuid import UUID

from text2sql.api.models import PublicError

MESSAGES = {
    "audit_unavailable": "Audit persistence is unavailable.",
    "pruning_failed": "Schema selection is unavailable.",
    "provider_failed": "The configured generation provider is unavailable.",
    "infrastructure_failed": "Query execution is unavailable.",
    "security_rejected": "Generated query was rejected.",
    "retry_exhausted": "Query correction budget was exhausted.",
    "generation_failed": "A query could not be generated.",
    "execution_failed": "The query could not be completed.",
    "internal_failed": "The request could not be completed.",
    "schema_unavailable": "Schema metadata is unavailable.",
    "invalid_request": "Request validation failed.",
    "body_too_large": "Request body exceeds 16384 bytes.",
}


class ApiError(Exception):
    def __init__(self, code: str, status: int, request_id: UUID | None = None) -> None:
        self.status = status
        self.public = PublicError(
            code=code, message=MESSAGES[code], request_id=request_id
        )
        super().__init__(MESSAGES[code])
