"""Execution-only validated configuration, independent of application credentials."""

from typing import Self

from psycopg.conninfo import conninfo_to_dict
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

QUERY_ROLE = "text2sql_query"


class ExecutionSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True, frozen=True
    )
    query_database_url: SecretStr = Field(repr=False)
    execution_pool_min_size: int = Field(default=1, ge=1, le=4)
    execution_pool_max_size: int = Field(default=2, ge=1, le=4)
    execution_acquire_timeout: float = Field(
        default=3, gt=0, le=30, allow_inf_nan=False
    )
    execution_statement_timeout_ms: int = Field(default=3000, ge=1, le=30000)
    execution_max_cost: float = Field(default=500, gt=0, le=100000, allow_inf_nan=False)
    execution_row_cap: int = Field(default=100, ge=1, le=100)

    @field_validator("query_database_url")
    @classmethod
    def query_identity(cls, value: SecretStr) -> SecretStr:
        try:
            info = conninfo_to_dict(value.get_secret_value())
            if (
                info.get("user") != QUERY_ROLE
                or not info.get("password")
                or not info.get("host")
                or not info.get("dbname")
                or set(info) - {"user", "password", "host", "port", "dbname", "sslmode"}
            ):
                raise ValueError
        except Exception:
            raise ValueError(
                "Explicit query-role connection credentials required"
            ) from None
        return value

    @model_validator(mode="after")
    def bounds(self) -> Self:
        if self.execution_pool_min_size > self.execution_pool_max_size:
            raise ValueError("Pool minimum exceeds maximum")
        return self
