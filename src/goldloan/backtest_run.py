"""Runs the backtest in backtest.py, saves its results, and scores them from the file.

The run and the scoring are separate steps. The run saves the odds and outcomes and says only
how many dates it covered. Those results are committed before anything reads a score.
"""

import csv
import os
import subprocess
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from itertools import repeat
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from goldloan import backtest
from goldloan.backtest import (
    MAIN_DAYS,
    MAIN_METHOD,
    MAIN_ROOMS,
    METHODS,
    PLACES,
    ROOMS,
    Case,
    Decision,
    Interval,
    Left,
    Row,
    Table,
)
from goldloan.forecast import FINAL, HORIZONS, Flags, Floats, Model, Settings
from goldloan.loan import RuleSet
from goldloan.price_store import Row as Stored
from goldloan.prices import FIRST_NEW_METHOD, LAST_OLD_METHOD, Book

RESULTS = Path("docs/backtest-results.csv")
REHEARSAL = Path("build/rehearsal-results.csv")
COLUMNS = (
    "forecast_date",
    "room_per_cent",
    "method",
    "days",
    "odds_a",
    "odds_b",
    "odds_c",
    "over",
    "over_without_duty_change",
)
METHOD_NAMES = {RuleSet.CURRENT: "current", RuleSet.OLDER: "older"}
BEFORE_THE_FALL = date(2026, 1, 30)  # knows prices up to 29 January


class BacktestError(Exception):
    """The backtest may not run, or its results cannot be used. Shown to the user."""


# Before a run


def check_rehearsal(stored: Sequence[Stored]) -> None:
    """The rehearsal may run only while no price of the test years is on the machine."""
    late = [row for row in stored if row.value.on > backtest.REHEARSAL_END]
    if late:
        raise BacktestError(
            f"{len(late)} stored values are dated after {backtest.REHEARSAL_END}. The rehearsal"
            " may not run while they are there."
        )
    if not stored:
        raise BacktestError("There are no stored prices.")


def check_final(results: Path, root: Path) -> str:
    """The commit that holds the code and the rule. The final run happens once, from there."""
    if results.exists():
        raise BacktestError(f"{results} exists, so the final run has already been done.")

    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
        if done.returncode:
            raise BacktestError(f"git {args[0]} failed: {done.stderr.strip()}")
        return done.stdout.strip()

    if git("status", "--porcelain"):
        raise BacktestError("Commit the code and the rule first: git has uncommitted changes.")
    return git("rev-parse", "HEAD")


# The run


def run(
    book: Book, first: date, settings: Settings = FINAL, *, workers: int | None = None
) -> tuple[list[Row], list[Left]]:
    """Every forecast date from the first one on. The order never depends on the workers."""
    dates = backtest.ended_dates(book, first, min(HORIZONS))
    count = workers or os.cpu_count() or 1
    if count == 1:
        found = [backtest.rows_on(book, on, settings) for on in dates]
    else:
        with ProcessPoolExecutor(count) as pool:
            jobs = pool.map(backtest.rows_on, repeat(book), dates, repeat(settings), chunksize=8)
            found = list(jobs)
    return [row for rows, _ in found for row in rows], [one for _, left in found for one in left]


def save(rows: Sequence[Row], path: Path) -> None:
    """All of a run or none of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".tmp")
    with draft.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(COLUMNS)
        for row in rows:
            case = row.case
            writer.writerow(
                [
                    case.on,
                    case.room,
                    METHOD_NAMES[case.method],
                    case.days,
                    *(f"{odds:.{PLACES}f}" for odds in row.odds),
                    int(case.over),
                    int(case.over_without_duty),
                ]
            )
    os.replace(draft, path)


def load(path: Path) -> list[Row]:
    methods = {name: method for method, name in METHOD_NAMES.items()}
    try:
        with path.open(newline="", encoding="utf-8") as file:
            lines = csv.reader(file)
            if tuple(next(lines)) != COLUMNS:
                raise ValueError("the columns are not the expected ones")
            return [
                Row(
                    Case(
                        date.fromisoformat(on),
                        int(room),
                        methods[method],
                        int(days),
                        {"0": False, "1": True}[over],
                        {"0": False, "1": True}[held],
                    ),
                    (float(a), float(b), float(c)),
                )
                for on, room, method, days, a, b, c, over, held in lines
            ]
    except (OSError, ValueError, KeyError, StopIteration) as error:
        raise BacktestError(f"{path} cannot be read: {error}") from error


def coverage(rows: Sequence[Row], left: Sequence[Left]) -> list[str]:
    """What the run covered. No odds, outcomes or scores."""
    lines = [f"{len(rows)} rows"]
    for days in HORIZONS:
        dates = sorted({row.case.on for row in rows if row.case.days == days})
        span = f", {dates[0]} to {dates[-1]}" if dates else ""
        lines.append(f"{days} days: {len(dates)} forecast dates{span}")
        for why, count in Counter(one.why for one in left if one.days == days).items():
            lines.append(f"  left out, {why}: {count}")
    return lines


# The scores, as Markdown


def _figure(value: float, scale: float, places: int, sign: str) -> str:
    return f"{value * scale:{sign}.{places}f}"


def _cell(found: Interval, *, scale: float = 1, places: int = 4, sign: str = "") -> str:
    value, low, high = (
        _figure(x, scale, places, sign) for x in (found.value, found.low, found.high)
    )
    return f"{value} ({low} to {high})"


def _points(found: Interval) -> str:
    return _cell(found, scale=100, places=1, sign="+")


def _table(head: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = [head, ["---"] * len(head), *rows]
    return ["| " + " | ".join(str(cell) for cell in line) + " |" for line in lines] + [""]


NAMES = [str(model) for model in Model]


def report(rows: Sequence[Row], book: Book, past: Book | None) -> list[str]:
    """Every score, worked out from saved results. Percentages and counts only, no prices.

    book is used for dates and for model C's draws. past holds prices to 2022, for the yardstick.
    """
    tables = {days: backtest.table_of(rows, days) for days in HORIZONS}
    main = tables[MAIN_DAYS]
    lines = ["### The decision", "", *decision_lines(backtest.decide(main))]
    lines += ["### How often it happened, and how many separate falls", ""]
    lines += _happened(tables)
    rates = backtest.usual_rates(past) if past else None
    lines += _scores(tables, rates, duty=True)
    lines += _scores(tables, None, duty=False)
    lines += _gaps(tables)
    lines += _calibration(tables)
    lines += _slices(main, book)
    lines += _before_the_fall(rows)
    lines += _excess(main.dates, book)
    return lines


def decision_lines(found: Decision) -> list[str]:
    lines = _table(
        ["Model", "Main score (95% interval)", "Safety check"],
        [[m, _cell(found.scores[m]), found.verdict(m)] for m in Model],
    )
    lines += _table(
        ["Improvement by C", "Main score (95% interval)"],
        [
            ["Over A", _cell(found.over_a, sign="+")],
            ["Over B", _cell(found.over_b, sign="+")],
        ],
    )
    lines += _table(
        ["Model", "Loan", "Average odds minus real frequency, points", "Unsafe", "Too cautious"],
        [
            [
                g.model,
                f"{g.room}%",
                _points(g.gap),
                "yes" if g.unsafe else "no",
                "yes" if g.too_cautious else "no",
            ]
            for g in found.gaps
        ],
    )
    return [
        *lines,
        f"C qualifies: {'yes' if found.qualifies else 'no'}. In line: "
        + "; ".join(str(m) for m in found.line)
        + f". **Ships: {found.ships or 'nothing'}.**",
        "",
    ]


def _happened(tables: dict[int, Table]) -> list[str]:
    body: list[list[object]] = []
    for days, table in tables.items():
        for method in METHODS:
            for room in ROOMS:
                over = table.over[method, room]
                groups = backtest.separate_falls(table.dates, over, days)
                count, top = int(over.sum()), sum(sorted(groups)[-2:])
                body.append(
                    [
                        days,
                        METHOD_NAMES[method],
                        f"{room}%",
                        f"{count} of {len(over)} ({100 * count / len(over):.1f}%)",
                        int(table.over_without_duty[method, room].sum()),
                        len(groups),
                        f"{100 * top / count:.0f}%" if count else "-",
                    ]
                )
    head = ["Days", "Method", "Loan", "Went over", "Without duty changes", "Separate falls"]
    return _table([*head, "In the two largest"], body)


def _scores(
    tables: dict[int, Table], rates: dict[tuple[RuleSet, int, int], float] | None, *, duty: bool
) -> list[str]:
    body: list[list[object]] = []
    for days, table in tables.items():
        places = backtest.resampled_places(len(table.dates))
        for method in METHODS:
            for room in ROOMS:
                misses = table.misses(method, room, duty=duty)
                line: list[object] = [days, METHOD_NAMES[method], f"{room}%"]
                line += [_cell(backtest.interval(column, places)) for column in misses.T]
                if rates:
                    rate = rates[method, room, days]
                    score = float(np.mean((rate - table.over[method, room]) ** 2))
                    line.append(f"{score:.4f} (always {100 * rate:.1f}%)")
                body.append(line)
    title = "Every Brier score" if duty else "Every Brier score, had the duty not changed"
    head = ["Days", "Method", "Loan", *NAMES, *(["Yardstick"] if rates else [])]
    return [f"### {title}", "", *_table(head, body)]


def _gaps(tables: dict[int, Table]) -> list[str]:
    body: list[list[object]] = []
    for days, table in tables.items():
        places = backtest.resampled_places(len(table.dates))
        for method in METHODS:
            for room in ROOMS:
                gaps = [backtest.gap_of(table, m, method, room, places) for m in Model]
                real = 100 * float(table.over[method, room].mean())
                body.append(
                    [days, METHOD_NAMES[method], f"{room}%", f"{real:.1f}%", *map(_points, gaps)]
                )
    title = "### Average odds minus how often it happened, in points"
    return [title, "", *_table(["Days", "Method", "Loan", "Happened", *NAMES], body)]


def calibration(table: Table, model: int, method: RuleSet) -> list[tuple[int, int, float, float]]:
    """The 5 and 10 per cent loans, grouped by odds to the nearest 10 per cent: the group, how
    many forecasts, their average odds, and how often it happened."""
    odds = np.concatenate([table.odds[method, room][:, model] for room in MAIN_ROOMS])
    over = np.concatenate([table.over[method, room] for room in MAIN_ROOMS])
    groups: NDArray[np.int64] = np.floor(odds * 10 + 0.5).astype(np.int64)
    return [
        (10 * g, int((groups == g).sum()), _mean(odds, groups == g), _mean(over, groups == g))
        for g in range(11)
        if (groups == g).any()
    ]


def _mean(values: Floats, chosen: Flags) -> float:
    return float(values[chosen].mean())


def _calibration(tables: dict[int, Table]) -> list[str]:
    body: list[list[object]] = []
    for days, table in tables.items():
        for i, name in enumerate(NAMES):
            for group, count, said, real in calibration(table, i, MAIN_METHOD):
                body.append([days, name, f"about {group}%", count, _percent(said), _percent(real)])
    head = ["Days", "Model", "Odds given", "Forecasts", "Average odds", "Happened"]
    title = "### Calibration, current method, 5 and 10 per cent loans together"
    return [title, "", *_table(head, body)]


def _percent(share: float) -> str:
    return f"{100 * share:.1f}%"


def _slices(main: Table, book: Book) -> list[str]:
    dates = main.dates
    ends = [on.toordinal() + MAIN_DAYS for on in dates]
    slices: list[tuple[str, list[bool]]] = [("All dates", [True] * len(dates))]
    slices += [(str(y), [on.year == y for on in dates]) for y in sorted({d.year for d in dates})]
    before = [end <= LAST_OLD_METHOD.toordinal() for end in ends]
    after = [on >= FIRST_NEW_METHOD for on in dates]
    slices += [
        ("Before NBP's change", before),
        ("Across it", [not (b or a) for b, a in zip(before, after, strict=True)]),
        ("After it", after),
        ("January to March 2026", [date(2026, 1, 1) <= on <= date(2026, 3, 31) for on in dates]),
    ]
    certain = [not backtest.uncertain_method(book, on, MAIN_DAYS) for on in dates]
    slices.append(('Without "method uncertain"', certain))
    body: list[list[object]] = []
    for method in METHODS:
        misses = main.main_misses(method)
        for name, chosen in slices:
            pick = np.array(chosen)
            if pick.any():
                real = [_percent(_mean(main.over[method, room], pick)) for room in MAIN_ROOMS]
                scores = [f"{_mean(column, pick):.4f}" for column in misses.T]
                body.append([METHOD_NAMES[method], name, int(pick.sum()), *real, *scores])
    head = ["Method", "Forecast dates", "Count", "5% loan went over", "10% loan went over"]
    title = "### Main score by period, 30 days (no intervals: too few separate periods)"
    return [title, "", *_table([*head, *NAMES], body)]


def _before_the_fall(rows: Sequence[Row]) -> list[str]:
    body = [
        [
            row.case.days,
            METHOD_NAMES[row.case.method],
            f"{row.case.room}%",
            *map(_percent, row.odds),
            "yes" if row.case.over else "no",
        ]
        for row in rows
        if row.case.on == BEFORE_THE_FALL
    ]
    if not body:
        return []
    title = f"### What each model said on {BEFORE_THE_FALL}, just before the fall"
    return [title, "", *_table(["Days", "Method", "Loan", *NAMES, "Went over"], body)]


def _excess(dates: Sequence[date], book: Book) -> list[str]:
    found = [e for on in dates if (e := backtest.excess_on(book, on, FINAL))]
    some = sum(e.per_draw > 0 for e in found)
    draw = np.array([e.per_draw for e in found])
    path = np.array([e.per_path for e in found])
    return [
        "### How often model C draws a one-day fall larger than any real one so far",
        "",
        *_table(
            ["", "Average", "Highest"],
            [
                ["Of single draws", f"{100 * draw.mean():.3f}%", f"{100 * draw.max():.3f}%"],
                ["Of 30-day paths, at least one", _percent(path.mean()), _percent(path.max())],
            ],
        ),
        f"It could draw one on {some} of {len(found)} forecast dates.",
        "",
    ]
