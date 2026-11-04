"""Application failures with deliberately public, stable details."""


class AppError(Exception):
    def __init__(self, *, code: str, public_message: str, status_code: int) -> None:
        super().__init__(public_message)
        self.code = code
        self.public_message = public_message
        self.status_code = status_code

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.public_message}


class DatabaseUnavailable(AppError):
    def __init__(self) -> None:
        super().__init__(
            code="database_unavailable",
            public_message="Database is unavailable.",
            status_code=503,
        )
