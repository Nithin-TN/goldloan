"""Command line: build the fact database and search it."""

import argparse
import sys
import warnings
from collections.abc import Sequence
from pathlib import Path

from goldloan import store
from goldloan.facts import FactError, OverdueFactWarning, load_facts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goldloan")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="check facts/*.yaml and build the database")
    build.add_argument("--facts", type=Path, default=Path("facts"))
    build.add_argument("--db", type=Path, default=Path("build/facts.db"))

    search = commands.add_parser("search", help="search the built database")
    search.add_argument("text")
    search.add_argument("--db", type=Path, default=Path("build/facts.db"))

    args = parser.parse_args(argv)
    if args.command == "build":
        return _build(args.facts, args.db)
    return _search(args.db, args.text)


def _build(directory: Path, db: Path) -> int:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", OverdueFactWarning)
        try:
            facts = load_facts(directory)
        except FactError as error:
            print(f"BUILD FAILED\n{error}", file=sys.stderr)
            return 1
    for warning in caught:
        print(f"warning: {warning.message}", file=sys.stderr)
    store.build(facts, db)
    print(f"Built {db} with {len(facts)} facts")
    return 0


def _search(db: Path, text: str) -> int:
    if not db.exists():
        print(f"{db} does not exist. Run: goldloan build", file=sys.stderr)
        return 1
    facts = store.search(db, text)
    if not facts:
        print("No matching facts")
    for fact in facts:
        print(f"{fact.id} (paragraph {fact.source_paragraph}, {fact.confidence}, {fact.as_of})")
        print(f"  {fact.statement}\n  {fact.source_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
