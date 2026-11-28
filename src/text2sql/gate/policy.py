"""Strict policy loading. No fallback, YAML aliases, merges, or duplicate keys."""

import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

from text2sql.gate.models import Code, Rejected


class GatePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    allowed_schemas: tuple[str, ...] = Field(
        min_length=1,
        json_schema_extra={
            "uniqueItems": True,
            "items": {"type": "string", "pattern": "^[a-z_][a-z0-9_]*$"},
        },
    )
    max_limit: int = Field(ge=1, le=100)
    max_joins: int = Field(ge=1, le=32)
    max_query_depth: int = Field(ge=1, le=16)
    blocked_functions: tuple[str, ...] = Field(
        min_length=1,
        json_schema_extra={
            "uniqueItems": True,
            "items": {"type": "string", "pattern": r"^[a-z_][a-z0-9_]*\*?$"},
        },
    )

    @field_validator("allowed_schemas", "blocked_functions", mode="before")
    @classmethod
    def sequences(cls, value: object) -> object:
        return tuple(value) if isinstance(value, list) else value

    @field_validator("allowed_schemas", "blocked_functions")
    @classmethod
    def normalized_unique(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not value or len(set(value)) != len(value):
            raise ValueError("Nonempty unique entries required")
        if any(not re.fullmatch(r"[a-z_][a-z0-9_]*\*?", v) for v in value):
            raise ValueError(
                "Only normalized names and trailing prefix globs supported"
            )
        return value

    @field_validator("allowed_schemas")
    @classmethod
    def business_schemas(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(
            "*" in v or v.startswith("pg_") or v in {"information_schema", "catalog"}
            for v in value
        ):
            raise ValueError("Reserved schema")
        return value


def load_policy(path: Path) -> GatePolicy:
    try:
        raw = path.read_text(encoding="utf-8")
        if len(raw) > 32_768:
            raise ValueError("Policy size")
        # compose inspects keys before SafeLoader would silently overwrite duplicates.
        if any(isinstance(e, yaml.events.AliasEvent) for e in yaml.parse(raw)):
            raise ValueError("YAML aliases unsupported")
        node = yaml.compose(raw, Loader=yaml.SafeLoader)
        if not isinstance(node, MappingNode):
            raise ValueError("Mapping required")
        keys: set[str] = set()
        for key, value in node.value:
            if not isinstance(key, ScalarNode) or key.value in keys:
                raise ValueError("Duplicate or complex key")
            keys.add(key.value)
            if isinstance(value, MappingNode) or (
                isinstance(value, SequenceNode)
                and any(not isinstance(item, ScalarNode) for item in value.value)
            ):
                raise ValueError("Nested structures unsupported")
        return GatePolicy.model_validate(yaml.safe_load(raw))
    except Exception:
        raise Rejected(Code.POLICY) from None
