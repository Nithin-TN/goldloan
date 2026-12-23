"""The SQLite build of the facts, with full-text search."""

import json
import os
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import date
from pathlib import Path

from goldloan.facts import Fact, Lender

_COLUMNS = tuple(Fact.model_fields)
_JSON_COLUMNS = ("value", "quote", "unquoted_numbers")
_SCHEMA = f"""
CREATE TABLE facts ({", ".join(_COLUMNS)});
CREATE VIRTUAL TABLE facts_fts
    USING fts5(topic, statement, quote, paragraph, tokenize='porter unicode61');
"""


def build(facts: Iterable[Fact], path: Path) -> None:
    """Write the database, replacing any old one only once the new one is complete."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".tmp")
    draft.unlink(missing_ok=True)
    try:
        with closing(sqlite3.connect(draft)) as db:
            db.executescript(_SCHEMA)
            for rowid, fact in enumerate(facts, start=1):
                row = fact.model_dump(mode="json")
                for column in _JSON_COLUMNS:
                    row[column] = json.dumps(row[column], ensure_ascii=False)
                marks = ", ".join("?" * (len(_COLUMNS) + 1))
                db.execute(
                    f"INSERT INTO facts (rowid, {', '.join(_COLUMNS)}) VALUES ({marks})",
                    (rowid, *(row[column] for column in _COLUMNS)),
                )
                db.execute(
                    "INSERT INTO facts_fts (rowid, topic, statement, quote, paragraph)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (
                        rowid,
                        fact.topic,
                        fact.statement,
                        " ".join(fact.quote),
                        f"paragraph {fact.source_paragraph}",
                    ),
                )
            db.commit()
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def history(path: Path, fact_id: str, lender: Lender | None) -> list[Fact]:
    """Every version of a fact for a lender, oldest first, including superseded ones."""
    return _query(
        path,
        "SELECT * FROM facts WHERE id = ? AND lender IS ? ORDER BY effective_from",
        fact_id,
        lender,
    )


def in_force(path: Path, fact_id: str, lender: Lender | None, on: date) -> Fact | None:
    """The version of a fact in force for a lender on a date, if there is one."""
    return next((f for f in history(path, fact_id, lender) if f.starts <= on <= f.ends), None)


def search(path: Path, text: str, lender: Lender | None = None) -> list[Fact]:
    """Facts containing every word of the text, best match first and ended rules last.

    With a lender, facts about other lenders are left out.
    """
    # Quoting each word stops FTS5 from reading user text as query syntax.
    words = [f'"{word}"' for word in text.replace('"', " ").replace("\0", " ").split()]
    if not words:
        return []
    return _query(
        path,
        "SELECT facts.* FROM facts_fts JOIN facts ON facts.rowid = facts_fts.rowid"
        " WHERE facts_fts MATCH ? AND (? IS NULL OR lender IS NULL OR lender = ?)"
        " ORDER BY effective_to IS NOT NULL, facts_fts.rank, facts.rowid",
        " ".join(words),
        lender,
        lender,
    )


def _query(path: Path, sql: str, *parameters: str | None) -> list[Fact]:
    # mode=ro: a missing database is an error, not a new empty file.
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute(sql, parameters).fetchall()
    facts: list[Fact] = []
    for row in rows:
        fields = dict(zip(_COLUMNS, row, strict=True))
        for column in _JSON_COLUMNS:
            fields[column] = json.loads(fields[column])
        facts.append(Fact.model_validate(fields))
    return facts
