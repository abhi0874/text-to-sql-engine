"""Identify a candidate payload, never certify SQL safety."""

import re

import sqlglot

from text2sql.generation.models import GenerationError


def extract(raw: str) -> str:
    text = raw.strip()
    if text.startswith("```"):
        match = re.fullmatch(
            r"```(?:sql)?\s*\n(.*?)\n```", text, re.DOTALL | re.IGNORECASE
        )
        if not match or "```" in match[1]:
            raise GenerationError("output_format", raw)
        text = match[1].strip()
    if not text or "```" in text:
        raise GenerationError("output_format", raw)
    # Parsing here checks payload cardinality only, not safety or catalog validity.
    # Unsafe single statements remain candidates for the mandatory downstream gate.
    try:
        from text2sql.gate.parser import GatePostgres

        statements = [
            s
            for s in sqlglot.parse(text, read=GatePostgres)
            if s is not None and not isinstance(s, sqlglot.exp.Semicolon)
        ]
        if len(statements) != 1 or not isinstance(
            statements[0],
            (sqlglot.exp.Query, sqlglot.exp.DML, sqlglot.exp.DDL, sqlglot.exp.Drop),
        ):
            raise ValueError
    except Exception:
        raise GenerationError("output_format", raw) from None
    return text
