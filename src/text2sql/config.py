"""Validated deployment configuration; no database defaults."""

from typing import Literal

from pydantic import Field, PostgresDsn, SecretStr, TypeAdapter, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    app_env: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr = Field(repr=False)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        try:
            dsn = TypeAdapter(PostgresDsn).validate_python(raw)
        except ValueError:
            raise ValueError("DATABASE_URL must be a valid PostgreSQL URL") from None
        if dsn.scheme not in {"postgres", "postgresql"}:
            raise ValueError("DATABASE_URL must use postgres or postgresql")
        if not dsn.path or dsn.path == "/":
            raise ValueError("DATABASE_URL must include a database name")
        return value
