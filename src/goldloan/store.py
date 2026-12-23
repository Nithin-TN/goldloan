"""The SQLite build of the facts, with full-text search."""

import json
import os
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import date
from pathlib import Path

from goldloan.facts import Fact

_COLUMNS = tuple(Fact.model_fields)
_SCHEMA = f"""
CREATE TABLE facts ({", ".join(_COLUMNS)});
CREATE VIRTUAL TABLE facts_fts USING fts5(topic, statement, paragraph, tokenize='porter unicode61');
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
                row["value"] = json.dumps(row["value"], ensure_ascii=False)
                marks = ", ".join("?" * (len(_COLUMNS) + 1))
                db.execute(
                    f"INSERT INTO facts (rowid, {', '.join(_COLUMNS)}) VALUES ({marks})",
                    (rowid, *(row[column] for column in _COLUMNS)),
                )
                db.execute(
                    "INSERT INTO facts_fts (rowid, topic, statement, paragraph)"
                    " VALUES (?, ?, ?, ?)",
                    (rowid, fact.topic, fact.statement, f"paragraph {fact.source_paragraph}"),
                )
            db.commit()
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def history(path: Path, fact_id: str) -> list[Fact]:
    """Every version of a fact, oldest first, including superseded ones."""
    return _query(path, "SELECT * FROM facts WHERE id = ? ORDER BY effective_from", fact_id)


def in_force(path: Path, fact_id: str, on: date) -> Fact | None:
    """The version of a fact in force on a date, if there is one."""
    return next((f for f in history(path, fact_id) if f.starts <= on <= f.ends), None)


def search(path: Path, text: str) -> list[Fact]:
    """Facts containing every word of the text, best match first."""
    # Quoting each word stops FTS5 from reading user text as query syntax.
    words = [f'"{word}"' for word in text.replace('"', " ").replace("\0", " ").split()]
    if not words:
        return []
    return _query(
        path,
        "SELECT facts.* FROM facts_fts JOIN facts ON facts.rowid = facts_fts.rowid"
        " WHERE facts_fts MATCH ? ORDER BY facts_fts.rank, facts.rowid",
        " ".join(words),
    )


def _query(path: Path, sql: str, parameter: str) -> list[Fact]:
    # mode=ro: a missing database is an error, not a new empty file.
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute(sql, (parameter,)).fetchall()
    facts: list[Fact] = []
    for row in rows:
        fields = dict(zip(_COLUMNS, row, strict=True))
        fields["value"] = json.loads(fields["value"])
        facts.append(Fact.model_validate(fields))
    return facts
