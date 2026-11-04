import pytest
from pydantic import ValidationError

from text2sql.config import Settings

LOCAL_URL = "postgresql://unit:fake-unit-secret@localhost/unit"


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("DATABASE_URL", "APP_ENV", "LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", LOCAL_URL)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    settings = Settings()
    assert settings.database_url.get_secret_value() == LOCAL_URL
    assert settings.app_env == "test"
    assert settings.log_level == "WARNING"
    assert "fake-unit-secret" not in repr(settings)
    assert "fake-unit-secret" not in settings.model_dump_json()


def test_missing_database_url() -> None:
    with pytest.raises(ValidationError, match="database_url"):
        Settings()


@pytest.mark.parametrize(
    "value",
    [
        "not-a-url",
        "sqlite:///local",
        "postgresql://localhost/",
        "postgresql+psycopg://localhost/unit",
        "postgresql://localhost:invalid/unit",
    ],
)
def test_invalid_database_url(value: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", value)
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings()


@pytest.mark.parametrize("name", ["APP_ENV", "LOG_LEVEL"])
def test_invalid_options(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", LOCAL_URL)
    monkeypatch.setenv(name, "invalid")
    with pytest.raises(ValidationError):
        Settings()


def test_invalid_config_error_does_not_display_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "http://user:private-password@localhost/db")
    with pytest.raises(ValidationError) as raised:
        Settings()
    assert "private-password" not in str(raised.value)
