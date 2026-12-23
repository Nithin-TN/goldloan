"""Command line: build the fact database, search it, and recheck its sources."""

import argparse
import sys
import warnings
from collections.abc import Sequence
from datetime import date
from pathlib import Path

from goldloan import sources, store
from goldloan.facts import Fact, FactError, Lender, OverdueFactWarning, load_facts


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goldloan")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="check facts/*.yaml and build the database")
    build.add_argument("--facts", type=Path, default=Path("facts"))
    build.add_argument("--db", type=Path, default=Path("build/facts.db"))

    search = commands.add_parser("search", help="search the built database")
    search.add_argument("text")
    search.add_argument("--lender", type=Lender, choices=list(Lender))
    search.add_argument("--db", type=Path, default=Path("build/facts.db"))

    check = commands.add_parser("check-sources", help="open every source and recheck the quotes")
    check.add_argument("--facts", type=Path, default=Path("facts"))

    args = parser.parse_args(argv)
    if args.command == "search":
        return _search(args.db, args.text, args.lender)

    facts = _load(args.facts)
    if facts is None:
        return 1
    if args.command == "build":
        store.build(facts, args.db)
        print(f"Built {args.db}: {len({f.id for f in facts})} rules, {len(facts)} citations")
        return 0
    return _check_sources(facts)


def _load(directory: Path) -> list[Fact] | None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", OverdueFactWarning)
        try:
            facts = load_facts(directory)
        except FactError as error:
            print(f"BUILD FAILED\n{error}", file=sys.stderr)
            return None
    for warning in caught:
        print(f"warning: {warning.message}", file=sys.stderr)
    return facts


def _search(db: Path, text: str, lender: Lender | None) -> int:
    if not db.exists():
        print(f"{db} does not exist. Run: goldloan build", file=sys.stderr)
        return 1
    found: dict[tuple[str, date], list[Fact]] = {}
    for fact in store.search(db, text, lender):
        found.setdefault((fact.id, fact.starts), []).append(fact)
    if not found:
        print("No matching facts")
    for versions in found.values():
        fact = versions[0]
        ended = f", ended {fact.effective_to}" if fact.effective_to else ""
        print(f"{fact.id} ({fact.confidence}, read {fact.as_of}{ended})\n  {fact.statement}")
        for source in versions:
            print(f"  - {source.source_title}, {source.source_paragraph}: {source.source_url}")
    return 0


def _check_sources(facts: list[Fact]) -> int:
    readable = [fact for fact in facts if fact.quote and not fact.checked_by_hand]
    problems = sources.check(readable)
    for problem in problems:
        print(problem, file=sys.stderr)
    quotes = sum(len(fact.quote) for fact in readable)
    print(f"{quotes} quotes in {len(readable)} citations checked, {len(problems)} problems")
    for fact in facts:
        if not fact.quote:
            print(f"NOT CHECKED, no quote ({fact.confidence}): {fact.id}, {fact.source_url}")
        elif fact.checked_by_hand:
            read = f"last read by hand on {fact.checked_by_hand}"
            print(f"NOT CHECKED, {read}: {fact.id}, {fact.source_url}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
