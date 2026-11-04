import io
import json
import logging
from datetime import datetime

from text2sql.logging import configure_logging


def test_json_logging_omits_exception_details() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream)
    logger = logging.getLogger("text2sql.unit")
    try:
        raise RuntimeError("postgresql://user:private-password@localhost/db")
    except RuntimeError:
        logger.warning("Database health check failed", exc_info=True)
    output = stream.getvalue()
    record = json.loads(output)
    assert record["message"] == "Database health check failed"
    assert record["level"] == "WARNING"
    assert record["logger"] == "text2sql.unit"
    assert datetime.fromisoformat(record["timestamp"]).tzinfo is not None
    assert "private-password" not in output
    assert "Traceback" not in output


def test_logging_setup_is_idempotent() -> None:
    stream = io.StringIO()
    configure_logging("INFO", stream)
    configure_logging("INFO", stream)
    logging.getLogger("text2sql.unit").info("Started")
    assert len(stream.getvalue().splitlines()) == 1
