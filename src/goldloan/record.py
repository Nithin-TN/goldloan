"""The accuracy record: what model A said each day, and later what happened.

Pure: no files, network or clock. There are two files, and both only ever grow. A forecast is
written once and never changed. Its outcome is a new line in the other file, added only after
the period has ended, by session 6's definitions in backtest.py.
"""

import csv
import io
import json
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from goldloan.backtest import cases_on, problem
from goldloan.forecast import AVERAGE_DAYS, Settings
from goldloan.prices import DRIFT, Book, Estimate
from goldloan.table import RULES, RecordOdds

FORECAST_COLUMNS = (
    "forecast_date", "rules", "room", "days", "until", "odds", "model", "settings", "commit",
)  # fmt: skip
OUTCOME_COLUMNS = ("forecast_date", "rules", "room", "days", "outcome", "note", "filled_on")
PLACES = 6
LONGEST_WAIT = 14  # days after a period ends that we wait for the exchange-rate check
YES, NO, LEFT_OUT = "yes", "no", "left out"
NOT_FULLY_CHECKED = "the exchange rate was not fully checked"

type Key = tuple[str, str, str, str]


class RecordError(Exception):
    """The record cannot be read, or would be changed. Nothing may be published."""


@dataclass(frozen=True)
class Pending:
    """A forecast with no outcome yet."""

    on: date
    rules: str
    room: int
    days: int

    @property
    def key(self) -> Key:
        return str(self.on), self.rules, str(self.room), str(self.days)


def add_forecast(
    record: str, odds: Sequence[RecordOdds], *, on: date, model: str, settings: Settings,
    commit: str,
) -> str:  # fmt: skip
    """The first forecast for a day stands, so a second one for that day changes nothing."""
    rows = read_rows(record, FORECAST_COLUMNS)
    if any(row["forecast_date"] == str(on) for row in rows):
        return record
    if rows and str(on) < rows[-1]["forecast_date"]:
        raise RecordError(f"A forecast for {on} cannot be added after a later one.")
    used = json.dumps(asdict(settings), sort_keys=True, separators=(",", ":"))
    return _append(
        record,
        FORECAST_COLUMNS,
        (
            (on, o.rules, o.room, o.days, on + timedelta(days=o.days), f"{o.odds:.{PLACES}f}",
             model, used, commit)
            for o in odds
        ),
    )  # fmt: skip


def add_outcomes(forecasts: str, outcomes: str, book: Book, *, today: date) -> str:
    """Fill in every period that has ended and whose exchange rates have been checked."""
    done = {_key(row) for row in read_rows(outcomes, OUTCOME_COLUMNS)}
    waiting: dict[tuple[date, int], list[Pending]] = {}
    for row in read_rows(forecasts, FORECAST_COLUMNS):
        if _key(row) not in done:
            one = Pending(
                date.fromisoformat(row["forecast_date"]),
                row["rules"],
                int(row["room"]),
                int(row["days"]),
            )
            waiting.setdefault((one.on, one.days), []).append(one)
    added: list[tuple[object, ...]] = []
    for (on, days), group in waiting.items():
        if not ended(book, on, days, today):
            continue
        if why := problem(book, on, days):
            added += [(*one.key, LEFT_OUT, why, today) for one in group]
            continue
        checked = rates_settled(book, on, days)
        if not checked and (today - on).days <= days + LONGEST_WAIT:
            continue
        over = {(c.method, c.room): c.over for c in cases_on(book, on, days)}
        note = "" if checked else NOT_FULLY_CHECKED
        added += [
            (*one.key, YES if over[RULES[one.rules], one.room] else NO, note, today)
            for one in group
        ]
    return _append(outcomes, OUTCOME_COLUMNS, added)


def ended(book: Book, on: date, days: int, today: date) -> bool:
    """As in session 6: a price came out on the last day or later. The book must also reach back
    far enough to hold the 30 days before the forecast."""
    if not book.estimates or on + timedelta(days=days) > today:
        return False
    first, last = book.estimates[0].dates.price_date, book.estimates[-1].dates.published_on
    return first <= on - timedelta(days=AVERAGE_DAYS) and on + timedelta(days=days) <= last


def rates_settled(book: Book, on: date, days: int) -> bool:
    """Whether H.10 has come far enough to say if a rupee rate in the period is doubtful.

    A doubtful stretch ends where the gap is DRIFT or less. Until such a day comes, on or after
    the last rate used, a stretch could still turn out to cover the period.
    """
    first, end = on - timedelta(days=AVERAGE_DAYS), on + timedelta(days=days)
    used: list[Estimate] = [e for e in book.estimates if first <= e.dates.price_date < end]
    last = max(e.dates.rate_date for e in used)
    return any(day >= last and abs(gap) <= DRIFT for day, gap in book.rate_differences.items())


def missed_days(forecasts: str, published: Iterable[date], today: date) -> list[date]:
    """Weekdays before today, since the record began, with a price from nbp.pl but no forecast.

    They are listed and never filled in: a forecast made later would not be a fair one.
    """
    done = {row["forecast_date"] for row in read_rows(forecasts, FORECAST_COLUMNS)}
    if not done:
        return []
    return sorted(
        d for d in set(published) if min(done) < str(d) < str(today) and str(d) not in done
    )


def only_grew(old: str, new: str) -> bool:
    return new.startswith(old)


def _key(row: dict[str, str]) -> Key:
    return row["forecast_date"], row["rules"], row["room"], row["days"]


def read_rows(text: str, columns: Sequence[str]) -> list[dict[str, str]]:
    if not text:
        return []
    lines = list(csv.reader(io.StringIO(text)))
    if lines[0] != list(columns) or not text.endswith("\n"):
        raise RecordError("The accuracy record is not in the expected form.")
    if any(len(line) != len(columns) for line in lines):
        raise RecordError("The accuracy record has a broken line.")
    return [dict(zip(columns, line, strict=True)) for line in lines[1:]]


def _append(text: str, columns: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    added = io.StringIO()
    write: Callable[[Iterable[object]], object] = csv.writer(added, lineterminator="\n").writerow
    if not text:
        write(columns)
    for row in rows:
        write(row)
    return text + added.getvalue()
