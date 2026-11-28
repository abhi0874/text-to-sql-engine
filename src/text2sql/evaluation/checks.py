"""Evaluation preconditions stay enabled under python -O."""


def require(condition: object, message: object = "Invalid evaluation asset") -> None:
    if not condition:
        raise ValueError(str(message))
