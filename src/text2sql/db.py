"""Health connectivity only; this is not a generated-query execution layer."""

import logging

import psycopg

from text2sql.config import Settings
from text2sql.errors import DatabaseUnavailable

logger = logging.getLogger(__name__)


async def check_database(settings: Settings) -> None:
    try:
        async with await psycopg.AsyncConnection.connect(
            settings.database_url.get_secret_value(),
            connect_timeout=3,
            autocommit=True,
            options="-c statement_timeout=3000",
        ) as connection:
            async with connection.cursor() as cursor:
                await cursor.execute("SELECT 1")
                row = await cursor.fetchone()
                if row != (1,):
                    raise DatabaseUnavailable()
    except psycopg.Error:
        logger.warning("Database health check failed")
        raise DatabaseUnavailable() from None
