import pytest

from text2sql.seed.dataset import fingerprint, generate


def test_determinism() -> None:
    first = generate(42)
    second = generate(42)
    assert first == second
    assert fingerprint(first) == fingerprint(second)
    assert fingerprint(first) != fingerprint(generate(43))
    assert fingerprint(first) == fingerprint(
        {k: list(reversed(v)) for k, v in first.items()}
    )


@pytest.mark.parametrize("scale", [0, 21])
def test_invalid_scale(scale: int) -> None:
    with pytest.raises(ValueError):
        generate(42, scale)


@pytest.mark.parametrize("target", ["postgres", "", "production"])
def test_reset_rejects_unrelated_database(target: str) -> None:
    from pydantic import SecretStr, ValidationError

    from text2sql.seed.load import SetupSettings

    with pytest.raises(ValidationError):
        SetupSettings(
            bootstrap_database_url=SecretStr(
                f"postgresql://text2sql_local:fake@localhost/{target}"
            )
        )
