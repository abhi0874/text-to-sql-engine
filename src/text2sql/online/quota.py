"""Durable atomic limits. A crashed active slot stays closed until owner recovery."""

from uuid import UUID

from text2sql.audit.repository import application_connection
from text2sql.config import Settings


class Limited(Exception):
    """No outbound operation is authorized."""


class Quota:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def submission(self, visitor: str) -> None:
        with application_connection(self.settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(140014)")
            for key, limit in (("submissions", 20), ("visitor:" + visitor, 2)):
                row = conn.execute(
                    "INSERT INTO online.usage(day,key,used) VALUES "
                    "((CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date,%s,1) "
                    "ON CONFLICT(day,key) DO UPDATE SET used=online.usage.used+1 "
                    "WHERE online.usage.used < %s RETURNING used",
                    (key, limit),
                ).fetchone()
                if row is None:
                    raise Limited("submission_limit")

    def begin(self, token_hash: str, owner: UUID) -> None:
        with application_connection(self.settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(140014)")
            used = conn.execute(
                "SELECT used FROM online.usage WHERE key='attempts' AND "
                "day=(CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date"
            ).fetchone()
            if used is not None and used[0] >= 5:
                raise Limited("daily_budget_exhausted")
            row = conn.execute(
                "UPDATE online.slot SET owner=%s WHERE singleton AND owner IS NULL "
                "RETURNING owner",
                (owner,),
            ).fetchone()
            if row is None:
                raise Limited("busy")
            row = conn.execute(
                "INSERT INTO online.tokens(hash) VALUES (%s) "
                "ON CONFLICT DO NOTHING RETURNING hash",
                (token_hash,),
            ).fetchone()
            if row is None:
                raise Limited("verification_reused")

    def attempt(self, owner: UUID) -> None:
        with application_connection(self.settings) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(140014)")
            if conn.execute(
                "SELECT owner FROM online.slot WHERE singleton"
            ).fetchone() != (owner,):
                raise Limited("busy")
            row = conn.execute(
                "INSERT INTO online.usage(day,key,used) VALUES "
                "((CURRENT_TIMESTAMP AT TIME ZONE 'UTC')::date,'attempts',1) "
                "ON CONFLICT(day,key) DO UPDATE SET used=online.usage.used+1 "
                "WHERE online.usage.used < 5 RETURNING used"
            ).fetchone()
            if row is None:
                raise Limited("daily_budget_exhausted")

    def finish(self, owner: UUID) -> None:
        with application_connection(self.settings) as conn:
            conn.execute(
                "UPDATE online.slot SET owner=NULL WHERE singleton AND owner=%s",
                (owner,),
            )
