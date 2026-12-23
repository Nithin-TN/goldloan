"""The test that decides which model ships, on forecast dates from 1 January 2023.

Pure: no files, network or clock. The rule below was written and committed before any price of
2023 to 2026 was fetched for this test. Nothing here may be changed after seeing its scores.

The test
- Forecast dates: every day a price was published, if the whole period ended by the newest
  publication day. So 30, 60 and 90 days each have their own last date.
- Loans: room for a fall of 5, 10, 15 or 20 per cent in the value on the forecast date, under
  each method. The amount owed never changes.
- Outcome: whether the real estimated price put the loan over on any day of the period, by the
  same test as the models. Duty changes count. The second outcome holds the duty at that of the
  last price known on the forecast date. It decides nothing.
- A date is left out if a "rupee rate doubtful" price is in its last 30 days or its period.

The decision rule
- Main score: the Brier score at 30 days under the current method, averaged over the 5 and 10
  per cent loans. Lower is better.
- C qualifies only if it beats A and B, and both 95 per cent intervals for the improvement are
  entirely above zero. Then it is first in line. If it does not qualify, it cannot ship.
- The baselines follow, better main score first. An exact tie goes to A.
- Safety check: a model fails if, for the 5 or the 10 per cent loan at 30 days under the current
  method, its average odds are more than 5 points below how often it happened, and the 95 per
  cent interval for that gap is entirely below zero.
- The first in line that passes ships. If none passes, nothing ships.
- Intervals: a circular block bootstrap with blocks of 63 forecast dates, 10,000 resamples and
  seed 6. Every model and loan uses the same resampled dates.

Also reported, and deciding nothing
- Too cautious: average odds more than 5 points above how often it happened.
- Separate falls: a group starts at the first "yes" date and takes in every later "yes" whose
  period overlaps that first one. The evidence is thin if the two largest groups hold more than
  half of the "yes" outcomes.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray

from goldloan.forecast import (
    AVERAGE_DAYS,
    HORIZONS,
    Floats,
    Known,
    Model,
    Settings,
    filtered_table,
    known_on,
    outlook_for,
    over_limit,
    valuation_days,
)
from goldloan.loan import MIN_CLOSES, RuleSet
from goldloan.prices import Book, Estimate, Method

FIRST = date(2023, 1, 1)
REHEARSAL_FIRST = date(2019, 1, 1)
REHEARSAL_END = date(2022, 12, 31)
ROOMS = (5, 10, 15, 20)  # per cent
METHODS = (RuleSet.CURRENT, RuleSet.OLDER)
PLACES = 6  # odds are rounded to this before they are saved, and scored from there

MAIN_DAYS = 30
MAIN_ROOMS = (5, 10)
MAIN_METHOD = RuleSet.CURRENT
MARGIN = 0.05
BLOCK = 63
RESAMPLES = 10_000
SEED = 6


# Outcomes


@dataclass(frozen=True)
class Case:
    """One loan over one period, and what really happened."""

    on: date
    room: int  # per cent
    method: RuleSet
    days: int
    over: bool
    over_without_duty: bool  # had the duty stayed as in the last known price


@dataclass(frozen=True)
class Row:
    """A case with the odds that each model gave, in the order of Model."""

    case: Case
    odds: tuple[float, ...]


@dataclass(frozen=True)
class Left:
    """A forecast date that is not scored for a period, and why."""

    on: date
    days: int
    why: str


def value_of(closes: Floats, method: RuleSet) -> float:
    """What the gold is worth from its last 30 days of closes, as in over_limit."""
    average = float(closes.mean())
    return min(average, float(closes[-1])) if method is RuleSet.CURRENT else average


def recent(known: Known) -> list[Estimate]:
    return [e for e in known.estimates if 1 <= (known.on - e.dates.price_date).days <= AVERAGE_DAYS]


def ended_dates(book: Book, first: date, days: int) -> list[date]:
    """The forecast dates whose whole period had ended when the newest price came out."""
    published = [e.dates.published_on for e in book.estimates]
    return [on for on in published if first <= on and on + timedelta(days=days) <= published[-1]]


def problem(book: Book, on: date, days: int) -> str | None:
    """Why a date cannot be scored for this period, or None."""
    touched = _touched(book, on, days)
    if any(e.doubtful for e in touched):
        return "the rupee rate is doubtful"
    before = sum(e.dates.published_on <= on for e in touched)
    if before < MIN_CLOSES:
        return f"only {before} closes in the last {AVERAGE_DAYS} days"
    return None


def _touched(book: Book, on: date, days: int) -> list[Estimate]:
    """Every price that the last 30 days or the period uses."""
    first, end = on - timedelta(days=AVERAGE_DAYS), on + timedelta(days=days)
    return [e for e in book.estimates if first <= e.dates.price_date < end]


def cases_on(book: Book, on: date, days: int) -> list[Case]:
    """What really happened to each loan. It looks ahead, so no model may see it."""
    used = _touched(book, on, days)
    known = sum(e.dates.published_on <= on for e in used)
    dates = [e.dates.price_date for e in used]
    real = np.array([float(e.per_gram) for e in used])
    duty = used[known - 1].duty.factor
    held = np.array(
        [
            float(e.per_gram if i < known else e.per_gram / e.duty.factor * duty)
            for i, e in enumerate(used)
        ]
    )
    period = valuation_days(dates, on, days)
    closes = np.column_stack([real, held])
    found: list[Case] = []
    for method in METHODS:
        value = value_of(real[:known], method)
        for room in ROOMS:
            limit = value * (1 - room / 100)
            over = over_limit(closes, period, [limit] * days, method).any(axis=0)
            found.append(Case(on, room, method, days, bool(over[0]), bool(over[1])))
    return found


# Forecasts


def odds_on(
    book: Book, on: date, settings: Settings
) -> dict[tuple[RuleSet, int, int], tuple[float, ...]] | str:
    """Each model's odds, by method, room and days. A message means that a model could not run."""
    known = known_on(book, on)
    outlook = outlook_for(known, recent(known), settings, None)
    odds: dict[tuple[RuleSet, int, int], list[float]] = {
        (method, room, days): [] for method in METHODS for room in ROOMS for days in HORIZONS
    }
    for model in Model:
        paths = outlook.paths[model]
        if isinstance(paths, str):
            return f"{model}: {paths}"
        past = np.broadcast_to(outlook.history[:, None], (len(outlook.history), paths.shape[1]))
        closes = np.concatenate([past, paths * outlook.history[-1]])
        for method in METHODS:
            value = value_of(outlook.history, method)
            for room in ROOMS:
                limit = value * (1 - room / 100)
                over = over_limit(closes, outlook.days, [limit] * len(outlook.days), method)
                for days in HORIZONS:
                    share = float(over[:days].any(axis=0).mean())
                    odds[method, room, days].append(round(share, PLACES))
    return {key: tuple(values) for key, values in odds.items()}


def rows_on(book: Book, on: date, settings: Settings) -> tuple[list[Row], list[Left]]:
    """One forecast date: a row for each loan, method and period that can be scored."""
    rows: list[Row] = []
    left: list[Left] = []
    periods: list[int] = []
    for days in HORIZONS:
        if on + timedelta(days=days) > book.estimates[-1].dates.published_on:
            continue
        if why := problem(book, on, days):
            left.append(Left(on, days, why))
        else:
            periods.append(days)
    if not periods:
        return rows, left
    odds = odds_on(book, on, settings)
    if isinstance(odds, str):
        return rows, left + [Left(on, days, odds) for days in periods]
    for days in periods:
        rows += [Row(c, odds[c.method, c.room, days]) for c in cases_on(book, on, days)]
    return rows, left


# Scores


@dataclass(frozen=True)
class Interval:
    """A figure with its 95 per cent block-bootstrap interval."""

    value: float
    low: float
    high: float


@dataclass(frozen=True)
class Table:
    """Every scored date for one period. Odds are by date and model."""

    days: int
    dates: tuple[date, ...]
    odds: dict[tuple[RuleSet, int], Floats]
    over: dict[tuple[RuleSet, int], Floats]
    over_without_duty: dict[tuple[RuleSet, int], Floats]

    def misses(self, method: RuleSet, room: int, *, duty: bool = True) -> Floats:
        """Squared errors, one column per model. Their average is the Brier score."""
        over = (self.over if duty else self.over_without_duty)[method, room]
        return (self.odds[method, room] - over[:, None]) ** 2

    def main_misses(self, method: RuleSet = MAIN_METHOD, *, duty: bool = True) -> Floats:
        return np.mean([self.misses(method, room, duty=duty) for room in MAIN_ROOMS], axis=0)


def table_of(rows: Iterable[Row], days: int) -> Table:
    """Raises ValueError if any date lacks a loan, or has one twice."""
    found: dict[tuple[RuleSet, int], dict[date, Row]] = {
        (method, room): {} for method in METHODS for room in ROOMS
    }
    for row in rows:
        if row.case.days == days:
            group = found[row.case.method, row.case.room]
            if row.case.on in group:
                raise ValueError(f"{row.case.on} is there twice")
            group[row.case.on] = row
    dates = sorted(found[MAIN_METHOD, MAIN_ROOMS[0]])
    if any(sorted(group) != dates for group in found.values()):
        raise ValueError("Some loans are missing on some dates.")

    def column(pick: Callable[[Row], object]) -> dict[tuple[RuleSet, int], Floats]:
        return {
            key: np.array([pick(group[on]) for on in dates], dtype=np.float64)
            for key, group in found.items()
        }

    return Table(
        days=days,
        dates=tuple(dates),
        odds=column(lambda row: row.odds),
        over=column(lambda row: row.case.over),
        over_without_duty=column(lambda row: row.case.over_without_duty),
    )


def resampled_places(
    count: int, *, block: int = BLOCK, resamples: int = RESAMPLES, seed: int = SEED
) -> NDArray[np.int64]:
    """Runs of neighbouring dates, joined end to end: one row per resample.

    Neighbouring forecasts share most of their period, so single days would make the evidence
    look far stronger than it is. The last date is followed by the first, so that every date
    counts equally.
    """
    blocks = -(-count // block)
    starts = np.random.default_rng(seed).integers(0, count, (resamples, blocks))
    places = (starts[:, :, None] + np.arange(block)) % count
    return places.reshape(resamples, -1)[:, :count]


def interval(values: Floats, places: NDArray[np.int64]) -> Interval:
    low, high = np.percentile(values[places].mean(axis=1), [2.5, 97.5])
    return Interval(float(values.mean()), float(low), float(high))


# The decision


class Verdict(StrEnum):
    TOO_LOW = "fails: odds clearly too low"
    PASS = "passes"


@dataclass(frozen=True)
class Gap:
    """Average odds minus how often it happened. Below zero understates the risk."""

    model: Model
    room: int
    gap: Interval

    @property
    def unsafe(self) -> bool:
        return self.gap.value < -MARGIN and self.gap.high < 0

    @property
    def too_cautious(self) -> bool:
        return self.gap.value > MARGIN


@dataclass(frozen=True)
class Decision:
    scores: dict[Model, Interval]
    over_a: Interval  # how much C improves on A; above zero is better
    over_b: Interval
    qualifies: bool  # whether C passed its own test
    line: tuple[Model, ...]  # the order in which models may ship
    gaps: tuple[Gap, ...]
    ships: Model | None

    def verdict(self, model: Model) -> Verdict:
        unsafe = any(g.unsafe for g in self.gaps if g.model is model)
        return Verdict.TOO_LOW if unsafe else Verdict.PASS


def gap_of(
    table: Table, model: Model, method: RuleSet, room: int, places: NDArray[np.int64]
) -> Interval:
    odds = table.odds[method, room][:, list(Model).index(model)]
    return interval(odds - table.over[method, room], places)


def decide(table: Table) -> Decision:
    """Apply the rule at the top of this file to the 30-day table."""
    if table.days != MAIN_DAYS or not table.dates:
        raise ValueError(f"The decision needs forecasts for {MAIN_DAYS} days.")
    places = resampled_places(len(table.dates))
    misses = table.main_misses()
    a, b, c = misses.T
    scores = {m: interval(misses[:, i], places) for i, m in enumerate(Model)}
    over_a, over_b = interval(a - c, places), interval(b - c, places)
    qualifies = all(gain.value > 0 and gain.low > 0 for gain in (over_a, over_b))
    baselines = sorted((Model.CONSTANT, Model.HISTORY), key=lambda m: scores[m].value)
    line = (*((Model.FILTERED,) if qualifies else ()), *baselines)
    gaps = tuple(
        Gap(m, room, gap_of(table, m, MAIN_METHOD, room, places))
        for m in Model
        for room in MAIN_ROOMS
    )
    unsafe = {g.model for g in gaps if g.unsafe}
    ships = next((m for m in line if m not in unsafe), None)
    return Decision(scores, over_a, over_b, qualifies, line, gaps, ships)


# Reported beside the decision


def separate_falls(dates: Sequence[date], over: Floats, days: int) -> list[int]:
    """How many "yes" dates each separate fall accounts for, in order."""
    groups: list[int] = []
    start: date | None = None
    for on, yes in zip(dates, over, strict=True):
        if not yes:
            continue
        if start is None or (on - start).days > days:
            start = on
            groups.append(0)
        groups[-1] += 1
    return groups


def thin(groups: Sequence[int]) -> bool:
    """Whether the two largest groups hold more than half of the "yes" outcomes."""
    return sum(sorted(groups)[-2:]) * 2 > sum(groups)


def usual_rates(book: Book) -> dict[tuple[RuleSet, int, int], float]:
    """The yardstick: how often each loan went over in periods that ended by 2022."""
    if any(e.dates.published_on > REHEARSAL_END for e in book.estimates):
        raise ValueError(f"The yardstick may only use prices published by {REHEARSAL_END}.")
    rates: dict[tuple[RuleSet, int, int], float] = {}
    for days in HORIZONS:
        found = [
            case
            for on in ended_dates(book, date.min, days)
            if not problem(book, on, days)
            for case in cases_on(book, on, days)
        ]
        for method in METHODS:
            for room in ROOMS:
                over = [c.over for c in found if c.method is method and c.room == room]
                rates[method, room, days] = float(np.mean(over))
    return rates


def uncertain_method(book: Book, on: date, days: int) -> bool:
    """Whether the last 30 days or the period use a "method uncertain" price."""
    return any(e.dates.method is Method.UNCERTAIN for e in _touched(book, on, days))


@dataclass(frozen=True)
class Excess:
    """How often model C draws a one-day fall larger than any real one so far."""

    per_draw: float
    per_path: float  # at least one in 30 days


def excess_on(book: Book, on: date, settings: Settings) -> Excess | None:
    known = known_on(book, on)
    table = filtered_table(known, settings)
    if isinstance(table, str):
        return None
    share = float(np.mean(table.moves < np.nanmin(known.moves)))
    weekdays = sum((on + timedelta(days=n)).weekday() < 5 for n in range(MAIN_DAYS))
    return Excess(share, 1 - (1 - share * settings.close_share) ** weekdays)
