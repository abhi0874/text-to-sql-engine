"""Public gate results and stable, sanitized rejection taxonomy."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Category(StrEnum):
    SECURITY = "security"
    CORRECTNESS = "correctness"
    UNSUPPORTED = "unsupported"
    INTERNAL = "internal"


class Code(StrEnum):
    PARSE = "parse_error"
    MULTIPLE = "multiple_statements"
    STATEMENT = "statement_not_allowed"
    MUTATION = "mutation_in_query"
    INTO = "select_into_not_allowed"
    LOCK = "locking_clause_not_allowed"
    FUNCTION = "blocked_function"
    SCHEMA = "schema_not_allowed"
    TABLE = "table_not_found"
    COLUMN = "column_not_found"
    AMBIGUOUS = "ambiguous_column"
    SCOPE = "invalid_alias_or_scope"
    SOURCE = "unsupported_from_source"
    UNSUPPORTED = "unsupported_construct"
    CARTESIAN = "cartesian_join"
    JOINS = "too_many_joins"
    DEPTH = "query_too_deep"
    LIMIT = "invalid_limit"
    POLICY = "invalid_policy"
    INTERNAL = "internal_validation_error"
    SIZE = "input_too_large"


DETAILS: dict[Code, tuple[Category, str]] = {
    Code.PARSE: (Category.CORRECTNESS, "SQL could not be parsed."),
    Code.MULTIPLE: (Category.SECURITY, "Exactly one statement is required."),
    Code.STATEMENT: (Category.SECURITY, "Statement is not allowed."),
    Code.MUTATION: (Category.SECURITY, "Mutation is not allowed in a query."),
    Code.INTO: (Category.SECURITY, "SELECT INTO is not allowed."),
    Code.LOCK: (Category.SECURITY, "Row locking is not allowed."),
    Code.FUNCTION: (Category.SECURITY, "Function is not approved."),
    Code.SCHEMA: (Category.SECURITY, "Schema is not approved."),
    Code.TABLE: (Category.CORRECTNESS, "Table is not in the approved catalog."),
    Code.COLUMN: (Category.CORRECTNESS, "Column could not be resolved."),
    Code.AMBIGUOUS: (Category.CORRECTNESS, "Column reference is ambiguous."),
    Code.SCOPE: (Category.CORRECTNESS, "Alias or query scope could not be resolved."),
    Code.SOURCE: (Category.UNSUPPORTED, "FROM source is not supported."),
    Code.UNSUPPORTED: (Category.UNSUPPORTED, "Query construct is not supported."),
    Code.CARTESIAN: (Category.SECURITY, "Join is not sufficiently constrained."),
    Code.JOINS: (Category.CORRECTNESS, "Query exceeds the join budget."),
    Code.DEPTH: (Category.CORRECTNESS, "Query exceeds the nesting budget."),
    Code.LIMIT: (Category.CORRECTNESS, "Row limit or offset is not supported."),
    Code.POLICY: (Category.INTERNAL, "Gate policy could not be validated."),
    Code.INTERNAL: (Category.INTERNAL, "SQL validation could not be completed."),
    Code.SIZE: (Category.UNSUPPORTED, "SQL exceeds the validation input budget."),
}


class Violation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    code: Code
    category: Category
    message: str
    location: str | None = None


class Rejected(Exception):
    def __init__(self, code: Code) -> None:
        category, message = DETAILS[code]
        self.violation = Violation(code=code, category=category, message=message)
        super().__init__(message)


class ValidationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    accepted: bool
    original_sql: str
    normalized_sql: str | None = None
    safe_sql: str | None = None
    violations: tuple[Violation, ...] = ()
    statement_type: str | None = None
    referenced_tables: tuple[str, ...] = ()
    referenced_columns: tuple[str, ...] = ()
    join_count: int = 0
    query_depth: int = 0
    effective_limit: int | None = None
