"""Command line: the fact database, its source check, and gold prices."""

import argparse
import sys
import warnings
from collections import Counter
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path

from goldloan import price_store, prices, sources, store, tuning
from goldloan.duty import DutyTable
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

    price = commands.add_parser("prices", help="fetch gold prices, check them, or show the latest")
    price.add_argument("action", choices=["fetch", "check", "latest"])
    price.add_argument("--data", type=Path, default=Path("data"))
    price.add_argument("--facts", type=Path, default=Path("facts"))

    tune = commands.add_parser("tune", help="score the forecast's settings on prices to 2022")
    tune.add_argument("--data", type=Path, default=Path("data"))
    tune.add_argument("--facts", type=Path, default=Path("facts"))

    args = parser.parse_args(argv)
    if args.command == "search":
        return _search(args.db, args.text, args.lender)

    if args.command == "prices" and args.action == "fetch":
        return _fetch_prices(args.data)

    facts = _load(args.facts)
    if facts is None:
        return 1
    if args.command == "prices":
        return _show_prices(args.action, args.data, facts)
    if args.command == "tune":
        return _tune(args.data, facts)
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


def _fetch_prices(data: Path) -> int:
    try:
        fetched = price_store.fetch(data, date.today())
    except price_store.PriceError as error:
        print(f"FETCH FAILED. The stored prices are unchanged.\n{error}", file=sys.stderr)
        return 1
    for warning in fetched.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print("New days: " + ", ".join(f"{s} {count}" for s, count in fetched.added.items()))
    return 0


def _show_prices(action: str, data: Path, facts: list[Fact]) -> int:
    today = date.today()
    try:
        raw = price_store.read(data)
    except price_store.PriceError as error:
        print(f"{error}\n{prices.NO_PRICE}", file=sys.stderr)
        return 1
    book = prices.build_book(raw, DutyTable(facts), today=today)
    print("\n".join(check_report(book) if action == "check" else latest_report(book, today)))
    return 0


def _tune(data: Path, facts: list[Fact]) -> int:
    try:
        raw = price_store.read(data)
    except price_store.PriceError as error:
        print(error, file=sys.stderr)
        return 1
    # Later prices never reach the book, and tuning refuses a book that has any.
    book = prices.build_book(raw, DutyTable(facts), today=tuning.CUTOFF)
    if not book.estimates:
        print(prices.NO_PRICE, file=sys.stderr)
        return 1
    print("\n".join(tune_report(tuning.compare(book))))
    return 0


def tune_report(found: tuning.Comparison) -> list[str]:
    """Scores only, so it is safe to share."""
    low, high = found.interval
    return [
        f"{found.dates} forecast dates, {found.first} to {found.last}."
        f" {found.removed} more left out because a move is missing.",
        "QLIKE for the next 30 days, lower is better:",
        *(f"  {name}: {score:.5f}" for name, score in found.qlike.items()),
        "Brier score for falls of 5 and 10 per cent in 30 days, lower is better:",
        *(f"  {name}: {score:.5f}" for name, score in found.brier.items()),
        f"GARCH's gain over the best EWMA: {found.gain:+.5f}, 95 per cent interval"
        f" {low:+.5f} to {high:+.5f} (blocks of {tuning.BLOCK} days, {tuning.RESAMPLES}"
        f" resamples, seed {tuning.SEED})",
        f"Model C: {'GARCH(1,1)' if found.garch_wins else tuning.ewma_name(found.decay)}",
        f"Model A: {tuning.constant_name(found.volatility_moves)}",
    ]


def check_report(book: prices.Book) -> list[str]:
    """Dates, counts and percentages only, so it is safe to share."""
    lines = [f"{series}: {count} usable days" for series, count in book.counts.items()]
    lines.append(f"estimates: {len(book.estimates)}")
    if book.estimates:
        first, last = book.estimates[0].dates, book.estimates[-1].dates
        lines.append(f"published from {first.published_on} to {last.published_on}")
    lines.append("Gold is not cross-checked: there is only one source.")
    if apart := book.rate_differences:
        disputed = {on: gap for on, gap in apart.items() if abs(gap) > prices.MAX_DIFFERENCE}
        errors = sum(abs(gap) > prices.DATA_ERROR for gap in disputed.values())
        lines.append(
            f"Exchange rate: {len(apart)} days compared with H.10, at most"
            f" {max(map(abs, apart.values())):.2f} per cent apart."
        )
        lines.append(
            f"  Over {prices.MAX_DIFFERENCE} per cent, kept: {len(disputed) - errors}."
            f" Over {prices.DATA_ERROR} per cent, not used: {errors}."
        )
        lines += [f"  {on}: {gap:+.2f}" for on, gap in disputed.items()]
    else:
        lines.append("Exchange rate: not cross-checked.")
    if doubtful := [e.dates.published_on for e in book.estimates if e.doubtful]:
        lines.append(
            f"Rupee rate doubtful: {len(doubtful)} estimates, published {doubtful[0]} to"
            f" {doubtful[-1]}. Kept, but not in the daily moves below."
        )
    if book.moves:
        lines.append("Daily moves without duty changes, in per cent:")
    for moves in book.moves:
        lines.append(
            f"  {moves.method}: {moves.count} moves, average size {moves.average_size:.2f},"
            f" spread {moves.spread:.2f}, largest {moves.largest:+.2f}"
        )
    if len(book.moves) > 1:
        lines.append("  Markets differ between periods too, so a gap is not proof of the change.")
        lines.append(f"  {prices.NEW_METHOD_NOTE}")
    lines.append(f"Flags: {len(book.flags)}")
    kinds = Counter((f.series, f.kind) for f in book.flags)
    lines += [f"  {count} x {series}, {kind}" for (series, kind), count in sorted(kinds.items())]
    lines += [f"  {f.on} {f.series}, {f.kind}: {f.text}" for f in book.flags]
    return lines


def latest_report(book: prices.Book, today: date) -> list[str]:
    found = prices.latest(book, today)
    if found.estimate is None:
        return [found.message or prices.NO_PRICE]
    dates = found.estimate.dates
    return [
        *(["PRICES ARE OLD"] if found.old else []),
        "ESTIMATE, rupees per gram:"
        f" 24 carat {found.estimate.per_gram:.2f}, 22 carat {found.estimate.at(Decimal(22)):.2f}",
        f"Gold price of {dates.price_date}, published {dates.published_on}",
        f"Rupee rate of {dates.rate_date}. Duty {found.estimate.duty.total.normalize():f} per cent",
        *(f"- {note}" for note in found.notes),
    ]


if __name__ == "__main__":
    raise SystemExit(main())
