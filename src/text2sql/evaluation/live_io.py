"""Local run locking, exact tree identity and atomic exclusive artifact publication."""

import fcntl
import hashlib
import json
import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from text2sql.evaluation.checks import require
from text2sql.evaluation.comparison import digest
from text2sql.evaluation.live_models import LiveRun, filename

RESULTS = Path("eval/results/step10")
STATE = Path(".cache/step10/preflight.json")


def tree_identity() -> tuple[str, bool, str]:
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    dirty = bool(
        subprocess.check_output(["git", "status", "--porcelain"], text=True).strip()
    )
    names = (
        subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]
        )
        .decode()
        .split("\0")
    )
    content = []
    for name in sorted(set(filter(None, names))):
        path = Path(name)
        if path.is_symlink():
            content.append((name, "symlink", os.readlink(path)))
        elif path.is_file():
            content.append(
                (
                    name,
                    "executable" if path.stat().st_mode & 0o111 else "file",
                    hashlib.sha256(path.read_bytes()).hexdigest(),
                )
            )
        else:
            content.append((name, "deleted", ""))
    return revision, dirty, digest(content)


@contextmanager
def live_lock() -> Iterator[None]:
    path = Path(".cache/step10/live.lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "Another Step 10 live process is running; sequential execution required"
            ) from None
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def read_runs(directory: Path = RESULTS) -> list[LiveRun]:
    return [
        LiveRun.model_validate_json(p.read_text())
        for p in sorted(directory.glob("*.json"))
    ]


def publish(run: LiveRun, directory: Path = RESULTS) -> Path:
    # Validate a fresh deserialization, including record consistency/content hash.
    data = run.model_dump_json(indent=2) + "\n"
    LiveRun.model_validate_json(data)
    directory.mkdir(parents=True, exist_ok=True)
    pending = directory / ".incomplete"
    pending.mkdir(exist_ok=True)
    temp = pending / (uuid4().hex + ".tmp")
    target = directory / filename(run)
    with temp.open("x") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        # Atomic no-clobber publication: rename alone would overwrite on POSIX.
        os.link(temp, target)
    finally:
        temp.unlink()
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    return target


def write_state(value: object) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE.with_name(uuid4().hex + ".tmp")
    with temp.open("x") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, STATE)


def require_prefix(runs: list[LiveRun], key_order: int) -> None:
    orders = sorted(r.run_order for r in runs)
    require(len(orders) == len(set(orders)), "Duplicate completed run keys")
    require(
        all(i in orders for i in range(1, key_order)),
        "Run the documented matrix in order; earlier run missing",
    )
