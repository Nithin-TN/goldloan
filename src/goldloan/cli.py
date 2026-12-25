"""Command line: facts, prices, forecasts, the daily job, and the checks around it."""

import argparse
import sys
import warnings
from collections import Counter
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from goldloan import (
    backtest,
    backtest_run,
    backup,
    daily,
    price_store,
    prices,
    questions,
    sources,
    store,
    tuning,
    watch,
)
from goldloan.duty import DutyTable
from goldloan.facts import (
    NOT_OFFICIAL,
    Fact,
    FactError,
    Lender,
    OverdueFactWarning,
    load_facts,
)
from goldloan.forecast import FINAL, OUR_PRICES, Settings, forecast, known_on, largest_fall
from goldloan.loan import Loan, Purpose, Repayment, assess


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="goldloan")
    commands = parser.add_subparsers(dest="command", required=True)

    build = commands.add_parser("build", help="check facts/*.yaml and build the database")
    build.add_argument("--facts", type=Path, default=Path("facts"))
    build.add_argument("--db", type=Path, default=Path("build/facts.db"))

    search = commands.add_parser("search", help="search the built database")
    search.add_argument("text")
    search.add_argument("--lender", type=Lender, choices=list(Lender))
    search.add_argument("--country", default=store.INDIA, help="two letters; IN unless given")
    search.add_argument("--db", type=Path, default=Path("build/facts.db"))

    check = commands.add_parser("check-sources", help="open every source and recheck the quotes")
    check.add_argument("--facts", type=Path, default=Path("facts"))

    ask = commands.add_parser("questions", help="the borrower questions that search is scored on")
    ask.add_argument("action", choices=["check", *questions.PAGES])
    ask.add_argument("--facts", type=Path, default=Path("facts"))
    ask.add_argument("--questions", type=Path, default=Path("evaluation"))
    ask.add_argument("--out", type=Path, default=Path("docs"), help="the folder for the page")

    price = commands.add_parser("prices", help="fetch gold prices, check them, or show the latest")
    price.add_argument("action", choices=["fetch", "check", "latest"])
    price.add_argument(
        "--until", type=date.fromisoformat, help="with fetch: store nothing dated after this day"
    )
    price.add_argument("--data", type=Path, default=Path("data"))
    price.add_argument("--facts", type=Path, default=Path("facts"))

    tune = commands.add_parser("tune", help="score the forecast's settings on prices to 2022")
    tune.add_argument("--data", type=Path, default=Path("data"))
    tune.add_argument("--facts", type=Path, default=Path("facts"))

    odds = commands.add_parser("forecast", help="odds for three made-up loans, without prices")
    odds.add_argument("--data", type=Path, default=Path("data"))
    odds.add_argument("--facts", type=Path, default=Path("facts"))

    test = commands.add_parser("backtest", help="the test on 2023 to 2026, and its rehearsal")
    test.add_argument("action", choices=["rehearse", "final", "score"])
    test.add_argument("--results", type=Path, help="where the results are saved, or read by score")
    test.add_argument("--data", type=Path, default=Path("data"))
    test.add_argument("--facts", type=Path, default=Path("facts"))

    day = commands.add_parser("daily", help="make and check the day's saved table; never pushes")
    day.add_argument("--state", type=Path, required=True, help="the last published files")
    day.add_argument("--out", type=Path, required=True, help="where the new files go")
    day.add_argument("--commit", required=True, help="the commit of this code, in full")
    day.add_argument("--retry", action="store_true", help="stop if today's work is already done")
    day.add_argument("--data", type=Path, default=Path("data/daily"))
    day.add_argument("--facts", type=Path, default=Path("facts"))

    save = commands.add_parser("backup", help="save main, tables and the evidence tag in one file")
    save.add_argument("--out", type=Path, required=True)
    save.add_argument("--remote", help="where to copy from, if not the remote named origin")

    restore = commands.add_parser("restore-check", help="restore a backup elsewhere and compare")
    restore.add_argument("file", type=Path)

    look = commands.add_parser("watch", help="is the last good table, or main, too old?")
    kinds = look.add_subparsers(dest="what", required=True)
    kinds.add_parser("tables").add_argument(
        "--state", type=Path, required=True, help="the published files"
    )
    kinds.add_parser("main").add_argument(
        "--last-commit", type=date.fromisoformat, required=True, help="its date"
    )

    args = parser.parse_args(argv)
    if args.command == "backup":
        return _backup(args.out, args.remote)
    if args.command == "restore-check":
        return _restore_check(args.file)
    if args.command == "watch":
        try:
            today = price_store.today()
        except price_store.PriceError as error:
            print(error, file=sys.stderr)
            return 1
        if args.what == "tables":
            return _say(watch.tables(args.state, today), "the last good table is recent.")
        return _say(watch.main_branch(args.last_commit, today), "main is active.")
    if args.command == "daily":
        return _daily(args)
    if args.command == "search":
        return _search(args.db, args.text, args.lender, args.country)

    if args.command == "prices" and args.action == "fetch":
        return _fetch_prices(args.data, args.until)

    facts = _load(args.facts)
    if facts is None:
        return 1
    if args.command == "questions":
        return _questions(args.action, args.questions, args.out, facts)
    if args.command == "prices":
        return _show_prices(args.action, args.data, facts)
    if args.command == "tune":
        return _tune(args.data, facts)
    if args.command == "forecast":
        return _forecast(args.data, facts)
    if args.command == "backtest":
        try:
            lines = _backtest(args.action, args.results, args.data, facts)
        except (price_store.PriceError, backtest_run.BacktestError) as error:
            print(error, file=sys.stderr)
            return 1
        print("\n".join(lines))
        return 0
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


def _search(db: Path, text: str, lender: Lender | None, country: str) -> int:
    if not db.exists():
        print(f"{db} does not exist. Run: goldloan build", file=sys.stderr)
        return 1
    try:
        found = store.as_shown(store.search(db, text, lender, country))
    except store.CountryNotCovered as error:
        print(error)
        return 0
    if not found:
        print("No matching facts")
    for versions in found:
        fact = versions[0]
        ended = f", ended {fact.effective_to}" if fact.effective_to else ""
        print(f"{fact.id} ({fact.confidence}, read {fact.as_of}{ended})\n  {fact.statement}")
        if all(source.kind in NOT_OFFICIAL for source in versions):
            print("  NOT A RULE: this comes from a lender, the press or a rating agency.")
        for source in versions:
            print(
                f"  - {source.source_title}, {source.source_paragraph}"
                f" [{source.country}, {source.kind}]: {source.source_url}"
            )
    return 0


def _questions(action: str, directory: Path, out: Path, facts: list[Fact]) -> int:
    try:
        bank = questions.load(directory, facts)
    except questions.QuestionError as error:
        print(f"QUESTIONS FAILED\n{error}", file=sys.stderr)
        return 1
    if action == "check":
        print("\n".join(questions.counts(bank)))
        return 0
    name, make = questions.PAGES[action]
    (out / name).write_text(make(bank, facts), encoding="utf-8")
    print(f"Wrote {out / name}")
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


def _fetch_prices(data: Path, until: date | None) -> int:
    try:
        fetched = price_store.fetch(data, price_store.today(), until=until)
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


def _daily(args: argparse.Namespace) -> int:
    try:
        today = price_store.today()
    except price_store.PriceError as error:
        print(error, file=sys.stderr)  # with no date there cannot be a status either
        return 1
    if args.retry and daily.done_today(args.state, today):
        print("Nothing to do: today's table is already published.")
        return 0
    if args.out.exists() and any(args.out.iterdir()):
        print(f"{args.out} is not empty.", file=sys.stderr)
        return 1
    result = daily.run(daily.Job(args.state, args.out, args.data, args.facts, today, args.commit))
    print("\n".join(result.lines), file=sys.stdout if result.good else sys.stderr)
    return 0 if result.good else 1


def _say(wrong: list[str], fine: str) -> int:
    print("\n".join(wrong) or f"OK: {fine}", file=sys.stderr if wrong else sys.stdout)
    return 1 if wrong else 0


def _backup(out: Path, remote: str | None) -> int:
    try:
        lines = backup.make(out, remote=remote)
    except backup.BackupError as error:
        print(f"NO BACKUP MADE. {error}", file=sys.stderr)
        return 1
    print("\n".join([f"Saved {out} and {backup.sums_of(out)}", *lines]))
    return 0


def _restore_check(bundle: Path) -> int:
    checks = backup.restore_check(bundle)
    for check in checks:
        print(f"{'FAILED' if check.problem else 'ok'}: {check.name}. {check.problem}".rstrip())
    good = not any(check.problem for check in checks)
    print("The backup restores." if good else "DO NOT RELY ON THIS BACKUP.")
    return 0 if good else 1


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
    return [
        f"{found.dates} forecast dates, {found.first} to {found.last}."
        f" {found.removed} more left out because a move is missing.",
        "QLIKE for the next 30 days, lower is better:",
        *(f"  {name}: {score:.5f}" for name, score in found.qlike.items()),
        "Brier score for falls of 5 and 10 per cent in 30 days. It decides nothing:",
        *(f"  {name}: {score:.5f}" for name, score in found.brier.items()),
        f"Closes: {found.closes} on {found.weekdays} weekdays",
        f"Model C: {tuning.ewma_name(found.decay)}",
        f"Model A: {tuning.constant_name(found.volatility_moves)}",
    ]


def _backtest(action: str, results: Path | None, data: Path, facts: list[Fact]) -> list[str]:
    """The two runs say only what they covered. Scores come from the saved file, by score."""
    raw = price_store.read(data)
    duty = DutyTable(facts)
    past = prices.build_book(raw, duty, today=backtest.REHEARSAL_END)
    if action == "rehearse":
        backtest_run.check_rehearsal(price_store.read_rows(data))
        rows, left = backtest_run.run(past, backtest.REHEARSAL_FIRST)
        path = results or backtest_run.REHEARSAL
        backtest_run.save(rows, path)
        return [f"REHEARSAL, saved to {path}", *backtest_run.coverage(rows, left)]
    book = prices.build_book(raw, duty, today=date.today())
    if action == "final":
        if results:
            raise backtest_run.BacktestError("The final run always saves to the same file.")
        path = backtest_run.RESULTS
        commit = backtest_run.check_final(path, Path.cwd())
        rows, left = backtest_run.run(book, backtest.FIRST)
        backtest_run.save(rows, path)
        return [
            f"Saved to {path}. Commit it before scoring it.",
            f"Code and rule: {commit}",
            *backtest_run.coverage(rows, left),
        ]
    rows = backtest_run.load(results or backtest_run.RESULTS)
    if any(row.case.on < backtest.FIRST for row in rows):
        note = (
            "REHEARSAL. These years were used for tuning, so this shows nothing about the models."
        )
        return [note, "", *backtest_run.report(rows, book, None)]
    return backtest_run.report(rows, book, past)


def _forecast(data: Path, facts: list[Fact]) -> int:
    today = date.today()
    try:
        raw = price_store.read(data)
    except price_store.PriceError as error:
        print(f"{error}\n{prices.NO_PRICE}", file=sys.stderr)
        return 1
    book = prices.build_book(raw, DutyTable(facts), today=today)
    print("\n".join(forecast_report(book, facts, today, FINAL)))
    return 0


def forecast_report(
    book: prices.Book, facts: list[Fact], today: date, settings: Settings
) -> list[str]:
    """Odds for three made-up loans. No price or rupee amount, so it is safe to share."""
    small = Loan(
        lender=Lender.NBFC,
        sanctioned_on=date(2026, 6, 1),
        valued_on=today,
        repayment=Repayment.OTHER,
        purpose=Purpose.CONSUMPTION,
        outstanding=Decimal(1),
        gold=prices.closing_prices(book, today).prices,
        net_weight=Decimal(10),
        purity=Decimal(22),
    )
    found = assess(small, facts)
    now = found.scenarios[0] if found.scenarios else None
    if now is None or now.gold_value is None or now.limit_used is None:
        return [found.message or (now and now.message) or prices.NO_PRICE]
    most = now.gold_value * now.limit_used / 100

    def owing(share: str) -> Decimal:
        return (most * Decimal(share)).quantize(Decimal("0.01"))

    ends = today + timedelta(days=45)
    loans: list[tuple[str, Loan, date | None]] = [
        (
            "Loan 1: from June 2026, owes 95% of the most allowed",
            replace(small, outstanding=owing("0.95"), gold=OUR_PRICES),
            None,
        ),
        (
            "Loan 2: from June 2025, owes 80% of the most allowed today",
            replace(
                small, sanctioned_on=date(2025, 6, 1), outstanding=owing("0.80"), gold=OUR_PRICES
            ),
            None,
        ),
        (
            f"Loan 3: bullet, matures on {ends}, will owe 90% of the most allowed",
            replace(
                small,
                repayment=Repayment.BULLET,
                outstanding=owing("0.87"),
                payable_at_maturity=owing("0.90"),
                gold=OUR_PRICES,
            ),
            ends,
        ),
    ]
    lines: list[str] = []
    notes: list[str] = []
    for title, loan, matures_on in loans:
        lines += ["", title]
        result = forecast(loan, book, facts, settings, on=today, matures_on=matures_on)
        if result.message:
            lines.append(f"  {result.message}")
        for scenario in result.scenarios:
            fall = scenario.today.further_fall
            room = f": room for a {fall}% fall in {scenario.today.fall_measured_from}"
            lines.append(f"  {scenario.rules}{room if fall is not None else ''}")
            if scenario.message:
                lines.append(f"    {scenario.message}")
            for model in scenario.models:
                each = ", ".join(
                    f"{o.days} days {100 * o.probability:.1f}% [{o.text}]" for o in model.odds
                )
                lines.append(f"    {model.model}: {each or model.message}")
                notes += [f"{model.model}: {note}" for note in model.notes]
        notes += result.notes
    if extreme := largest_fall(known_on(book, today), settings):
        lines += [
            "",
            f"Largest one-day fall model C can draw today: {extreme.fall:.1f}%, from the move to"
            f" {extreme.from_day}. Largest real one: {extreme.real_fall:.1f}%, {extreme.real_day}.",
        ]
    return [
        f"Forecast of {today}. Unrounded odds are for checking, not for users.",
        *lines,
        "",
        *(f"- {note}" for note in dict.fromkeys(notes)),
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
