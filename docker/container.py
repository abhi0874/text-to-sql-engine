"""Compose-only URL adaptation; the service never receives bootstrap credentials."""

import os
import subprocess
import sys
from urllib.parse import urlsplit, urlunsplit


def main() -> None:
    mode = sys.argv[1]
    if mode not in {"serve", "reset"}:
        raise SystemExit("Expected serve or reset")
    host = "db" if mode == "serve" else "127.0.0.1"
    names = ["DATABASE_URL", "QUERY_DATABASE_URL"]
    if mode == "reset":
        names.append("BOOTSTRAP_DATABASE_URL")
    for name in names:
        value = urlsplit(os.environ[name])
        # Preserve encoded userinfo; do not print connection URLs.
        userinfo, separator, _ = value.netloc.rpartition("@")
        if not separator:
            raise SystemExit("Explicit database credentials required")
        os.environ[name] = urlunsplit(value._replace(netloc=f"{userinfo}@{host}:5432"))
    if mode == "reset":
        for module in ("text2sql.seed.load", "text2sql.catalog.refresh"):
            subprocess.run([sys.executable, "-m", module], check=True)
    else:
        os.execvp(
            "uvicorn",
            ["uvicorn", "text2sql.api.app:app", "--host", "0.0.0.0", "--port", "8000"],
        )


if __name__ == "__main__":
    main()
