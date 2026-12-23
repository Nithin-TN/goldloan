"""The odds that a gold loan goes over its limit in the next 30, 60 or 90 days.

Pure: no files, network or clock. Each model only makes possible future prices. One shared
test, which follows loan.py, then decides on which days a loan is over its limit. Nothing here
says where the gold price is heading.

Money, limits and today's top-up are Decimal and come from loan.py. Floats are used only
inside a simulation.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal, localcontext
from enum import StrEnum
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from goldloan.facts import Fact
from goldloan.loan import (
    MIN_CLOSES,
    ClosingPrices,
    Loan,
    Repayment,
    RuleSet,
    RupeeValues,
    Scenario,
    assess,
)
from goldloan.prices import NO_PRICE, OLD_AFTER, Book, Estimate, closing_prices

type Floats = NDArray[np.float64]
type Flags = NDArray[np.bool_]

HORIZONS = (30, 60, 90)  # calendar days
AVERAGE_DAYS = 30  # as in the valuation facts; a test compares the two
TOO_OLD = 7  # days since publication; nbp.pl's longest usual break is 6
BURN_IN = 60  # moves that start the first volatility, and are not redrawn
# Prices given to loan.py are rounded to six places, so closer than this is "exactly at the limit".
TOLERANCE = 1e-9

# In a loan's gold field, this means "use the estimates in the book".
OUR_PRICES = ClosingPrices(())

NOTES = (
    "These odds are an estimate, not a promise. They are about your loan's limit, not about where"
    " the gold price is heading.",
    "Future changes in import duty are not forecast. A duty cut can cause a top-up by itself: in"
    " July 2024 one took about 7.8 per cent off the price.",
    "Every calendar day is checked. As in the past, a few weekdays have no new price.",
)
SAME_AMOUNT_NOTE = (
    "Assumes the amount owed stays the same. Interest that is added to the loan would raise the"
    " odds."
)
NO_MATURITY_NOTE = (
    "No maturity date was given, so the loan is assumed to run past the whole period."
)
TYPED_NOTE = (
    "Odds need 30 days of closing prices, so there are none for a single rate or value. The top-up"
    " today can still be worked out."
)
HISTORY_NOTE = (
    "This model replays past price moves as they were, so it also carries gold's past trend."
)
REDRAW_NOTE = (
    "This model redraws past days one at a time at today's volatility. It does not repeat runs of"
    " bad days, so the odds for 60 and 90 days could be too low."
)


class Model(StrEnum):
    CONSTANT = "A, constant volatility"
    HISTORY = "B, history"
    FILTERED = "C, filtered historical simulation"


@dataclass(frozen=True)
class Settings:
    volatility_moves: int | None  # model A: how many past moves to measure; None for all
    decay: float  # model C: the weight that EWMA keeps on the past each day
    close_share: float  # models A and C: the chance that a weekday has a close
    paths: int = 120_000  # a 95 per cent margin of at most 0.28 points
    seed: int = 5
    min_moves_a: int = 250
    min_separate_b: int = 10  # windows of the longest length that do not overlap
    min_moves_c: int = 750


# Chosen once by `goldloan tune`, on prices published by 31 December 2022, and committed before
# any forecast on real prices. Session 6 may not change these after seeing its results.
FINAL = Settings(
    volatility_moves=250,
    decay=0.97,
    close_share=2522 / 2607,  # closes and weekdays from January 2013 to December 2022
)

# The model that users see, and the only place that says so. In session 6's test on 2023 to 2026,
# A had the best main score (0.0641; C 0.0707, B 0.0763) and passed the safety check. C could ship
# only by clearly beating both A and B, and it scored worse than A. See docs/validation-report.md.
SHIPS = Model.CONSTANT


# What was known


@dataclass(frozen=True)
class Known:
    """Everything that had been published by the forecast date, and nothing later."""

    on: date
    estimates: tuple[Estimate, ...]
    moves: Floats  # moves[i] is the log move from estimate i to i + 1; NaN if left out


def known_on(book: Book, on: date) -> Known:
    estimates = tuple(e for e in book.estimates if e.dates.published_on <= on)
    return Known(on, estimates, daily_moves(estimates))


def daily_moves(estimates: Sequence[Estimate]) -> Floats:
    """Log moves without duty changes. A move that touches a doubtful day is NaN.

    Nothing is trimmed, and the days on either side of a left-out move are not joined.
    """
    prices = np.array([float(e.per_gram / e.duty.factor) for e in estimates], dtype=np.float64)
    moves = np.diff(np.log(prices))
    for i, (before, after) in enumerate(pairwise(estimates)):
        if before.doubtful or after.doubtful:
            moves[i] = np.nan
    return moves


def usable(moves: Floats) -> Floats:
    return moves[~np.isnan(moves)]


def ewma_variance(moves: Floats, decay: float) -> Floats:
    """The variance expected for each move, from earlier moves only, and for the next one.

    The day's own move is not used: it would shrink every crash when its size is divided by
    that day's volatility. The first BURN_IN moves have no value (NaN).
    """
    result = np.full(len(moves) + 1, np.nan)
    start: list[float] = []
    variance = np.nan
    for i, move in enumerate(moves):
        if len(start) == BURN_IN:
            result[i] = variance
        if np.isnan(move):
            continue
        if len(start) < BURN_IN:
            start.append(float(move) ** 2)
            variance = float(np.mean(start))
        else:
            variance = decay * variance + (1 - decay) * float(move) ** 2
    if len(start) == BURN_IN:
        result[-1] = variance
    return result


# The three models. Each gives price factors: one row per future weekday, one column per path.
# A factor is the price divided by the last known price. NaN means no close that day: the day is
# missing, not a repeat of the price before. A message means the model cannot run.


def with_closed_days(moves: Floats, share: float, seed: int) -> Floats:
    """Price factors from log moves, with no close on some weekdays.

    The days are drawn apart from the moves, so they never change which moves are drawn. The
    move drawn for a day with no close is not used, and the next one is an ordinary draw.
    """
    closed = np.random.default_rng([seed, 1]).random(moves.shape) >= share
    factors: Floats = np.exp(np.cumsum(np.where(closed, 0.0, moves), axis=0))
    factors[closed] = np.nan
    return factors


def normal_paths(volatility: float, steps: int, count: int, seed: int, share: float) -> Floats:
    """Random moves whose average price factor is 1: no trend in the price."""
    draws = np.random.default_rng(seed).standard_normal((steps, count))
    return with_closed_days(draws * volatility - volatility**2 / 2, share, seed)


def constant_paths(known: Known, steps: int, settings: Settings) -> Floats | str:
    moves = usable(known.moves)
    if len(moves) < settings.min_moves_a:
        return _too_little(len(moves), settings.min_moves_a, "daily moves")
    if settings.volatility_moves:
        moves = moves[-settings.volatility_moves :]
    volatility = float(np.std(moves))
    return normal_paths(volatility, steps, settings.paths, settings.seed, settings.close_share)


@dataclass(frozen=True)
class Windows:
    """Past runs of weekdays that model B can replay."""

    starts: NDArray[np.int64]  # places on the list of weekdays, each with a real close
    removed: int  # runs left out because they cross a left-out move
    factors: Floats  # one row per weekday, one column per run; NaN where there was no close

    def separate(self, steps: int) -> int:
        """How many of them do not overlap."""
        count, free = 0, -1
        for start in self.starts:
            if start >= free:
                count, free = count + 1, int(start) + steps
        return count


def past_windows(known: Known, steps: int) -> Windows:
    """Runs of this many weekdays that had ended by the forecast date.

    Each starts from a real close, and past holidays stay in place. A run has ended if a price
    of its last weekday, or of a later one, was published.
    """
    dates = [e.dates.price_date for e in known.estimates]
    span = (dates[-1] - dates[0]).days + 1
    slots = [d for n in range(span) if (d := dates[0] + timedelta(days=n)).weekday() < 5]
    # For each weekday, the newest close so far, and whether that day has its own.
    newest = np.array([bisect_right(dates, day) - 1 for day in slots], dtype=np.int64)
    own = set(dates)
    has_close: Flags = np.array([day in own for day in slots], dtype=np.bool_)
    level = np.concatenate([[0.0], np.cumsum(np.nan_to_num(known.moves))])[newest]
    missing = np.concatenate([[0], np.cumsum(np.isnan(known.moves))])[newest]

    starts = np.flatnonzero(has_close[: max(0, len(slots) - steps)])
    whole = missing[starts + steps] == missing[starts]
    starts = starts[whole]
    rows = starts + np.arange(1, steps + 1)[:, None]
    factors: Floats = np.exp(level[rows] - level[starts])
    factors[~has_close[rows]] = np.nan
    return Windows(starts, int((~whole).sum()), factors)


def history_paths(known: Known, steps: int, settings: Settings) -> Floats | str:
    """steps covers the longest period, so 30, 60 and 90 days all use the same runs."""
    windows = past_windows(known, steps)
    separate = windows.separate(steps)
    if separate < settings.min_separate_b:
        return _too_little(separate, settings.min_separate_b, "separate past periods")
    return windows.factors


@dataclass(frozen=True)
class Redraw:
    """The one-day log moves that model C can draw, and the move each one comes from."""

    moves: Floats
    places: NDArray[np.int64]  # index into Known.moves


def redraw_table(known_moves: Floats, variance: Floats, today: float) -> Redraw:
    """Past moves scaled from their own day's volatility to today's, with no trend in the price.

    Dividing by the average factor makes the expected price tomorrow equal to today's.
    Centring the log moves alone would leave a small upward trend.
    """
    places = np.flatnonzero(~np.isnan(known_moves) & ~np.isnan(variance[:-1]))
    scaled = known_moves[places] / np.sqrt(variance[places]) * np.sqrt(today)
    average = float(np.exp(scaled).mean())
    return Redraw(scaled - np.log(average), places)


def filtered_table(known: Known, settings: Settings) -> Redraw | str:
    count = len(usable(known.moves))
    if count < settings.min_moves_c:
        return _too_little(count, settings.min_moves_c, "daily moves")
    variance = ewma_variance(known.moves, settings.decay)
    if np.nanmin(variance) <= 0:
        return "The prices in the history do not move, so this model cannot use them."
    return redraw_table(known.moves, variance, float(variance[-1]))


def filtered_paths(known: Known, steps: int, settings: Settings) -> Floats | str:
    table = filtered_table(known, settings)
    if isinstance(table, str):
        return table
    rng = np.random.default_rng(settings.seed)
    picks = rng.integers(0, len(table.moves), (steps, settings.paths))
    return with_closed_days(table.moves[picks], settings.close_share, settings.seed)


@dataclass(frozen=True)
class Extreme:
    """The largest one-day fall that model C can draw, beside the largest real one."""

    fall: float  # per cent
    from_day: date  # the price_date of the move it comes from
    real_fall: float
    real_day: date


def largest_fall(known: Known, settings: Settings) -> Extreme | None:
    table = filtered_table(known, settings)
    if isinstance(table, str):
        return None

    def day(move: int) -> date:
        return known.estimates[move + 1].dates.price_date

    worst, real = int(np.argmin(table.moves)), int(np.nanargmin(known.moves))
    return Extreme(
        fall=float(-np.expm1(table.moves[worst]) * 100),
        from_day=day(int(table.places[worst])),
        real_fall=float(-np.expm1(known.moves[real]) * 100),
        real_day=day(real),
    )


def _too_little(have: int, need: int, what: str) -> str:
    return f"Too little price history for this model: {have} {what}, and it needs {need}."


PATHS: dict[Model, Callable[[Known, int, Settings], Floats | str]] = {
    Model.CONSTANT: constant_paths,
    Model.HISTORY: history_paths,
    Model.FILTERED: filtered_paths,
}


# When a loan is over its limit


@dataclass(frozen=True)
class Day:
    """A valuation day. Rows first to last - 1 are the weekdays in the 30 days before it."""

    on: date
    first: int
    last: int


def valuation_days(close_dates: Sequence[date], after: date, count: int) -> list[Day]:
    """Every calendar day after a date, each with its own 30 days of closes, as in loan.py."""
    days = [after + timedelta(days=n) for n in range(1, count + 1)]
    return [
        Day(
            on,
            bisect_left(close_dates, on - timedelta(days=AVERAGE_DAYS)),
            bisect_left(close_dates, on),
        )
        for on in days
    ]


def gold_values(closes: Floats, days: Sequence[Day], rules: RuleSet) -> Iterator[Floats]:
    """What the gold is worth on each day, on every path. Do not change the arrays it gives.

    closes has one row per weekday, with NaN where there was no close. As in loan.py, such a day
    is not in the average, and the previous close is the latest real one.
    """
    real = ~np.isnan(closes)
    total = np.zeros((closes.shape[0] + 1, closes.shape[1]))
    np.cumsum(np.where(real, closes, 0.0), axis=0, out=total[1:])
    count = np.zeros(total.shape, dtype=np.int32)
    np.cumsum(real, axis=0, out=count[1:])
    latest = closes.copy()
    for i in range(1, len(latest)):
        np.copyto(latest[i], latest[i - 1], where=~real[i])
    for day in days:
        value = (total[day.last] - total[day.first]) / (count[day.last] - count[day.first])
        if rules is RuleSet.CURRENT:
            np.minimum(value, latest[day.last - 1], out=value)
        yield value


def over_limit(
    closes: Floats, days: Sequence[Day], lowest: Sequence[float], rules: RuleSet
) -> Flags:
    """Whether each path is over the limit on each day: one row per day, one column per path.

    lowest is the price below which the loan is over, by day. Exactly at the limit is not over.
    """
    over = np.zeros((len(days), closes.shape[1]), dtype=np.bool_)
    values = gold_values(closes, days, rules)
    for i, (value, limit) in enumerate(zip(values, lowest, strict=True)):
        over[i] = value < limit * (1 - TOLERANCE)
    return over


# The forecast


@dataclass(frozen=True)
class Odds:
    days: int
    until: date  # earlier than the full period if the loan matures first
    probability: float  # for scoring only; show text
    margin: float | None  # simulation error, 95 per cent, in points; None for model B
    text: str


@dataclass(frozen=True)
class ModelOdds:
    model: Model
    used: Model  # A when C could not run
    message: str | None  # why there are no odds
    odds: tuple[Odds, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class ScenarioOdds:
    """Odds under one set of rules. today is loan.py's result, with the top-up."""

    rules: RuleSet
    today: Scenario
    message: str | None
    models: tuple[ModelOdds, ...]


@dataclass(frozen=True)
class Forecast:
    on: date
    message: str | None
    published_on: date | None  # of the newest price used
    old: bool
    scenarios: tuple[ScenarioOdds, ...]
    notes: tuple[str, ...]


@dataclass(frozen=True)
class Outlook:
    """The days to check and the closes they need."""

    days: list[Day]
    history: Floats  # the real closes, in rupees
    paths: dict[Model, Floats | str]
    known: Known
    steps: int


def forecast(
    loan: Loan,
    book: Book,
    facts: Sequence[Fact],
    settings: Settings,
    *,
    on: date,
    matures_on: date | None = None,
    owed: Mapping[date, Decimal] | None = None,
) -> Forecast:
    """Odds from all three models, under each set of rules. Bad input gives a message.

    loan.gold must be OUR_PRICES. owed gives the amount owed from each date on; before the
    first date, and without it, the loan's outstanding amount is used.
    """
    if loan.gold != OUR_PRICES:
        return Forecast(on, TYPED_NOTE, None, False, (), ())
    known = known_on(book, on)
    if not known.estimates:
        return Forecast(on, NO_PRICE, None, False, (), ())
    ours = closing_prices(book, on)
    published = known.estimates[-1].dates.published_on
    age = (on - published).days
    notes = list(ours.notes)
    if age > OLD_AFTER:
        notes.insert(0, f"Prices are old: the last good one was published {age} days ago.")

    def stop(message: str) -> Forecast:
        return Forecast(on, message, published, age > OLD_AFTER, (), tuple(notes))

    if age > TOO_OLD:
        return stop(
            f"The last good price was published on {_day(published)}. That is too old for odds."
        )
    if matures_on is not None and matures_on <= on:
        return stop(f"This loan matured on {_day(matures_on)}, so there is nothing to forecast.")
    loan = replace(loan, valued_on=on, gold=ours.prices)
    result = assess(loan, facts)
    if result.message:
        return stop(result.message)
    recent = [e for e in known.estimates if 1 <= (on - e.dates.price_date).days <= AVERAGE_DAYS]
    if len(recent) < MIN_CLOSES:
        return stop(
            f"There are only {len(recent)} closing prices in the last {AVERAGE_DAYS} days. Odds"
            f" need {MIN_CLOSES}."
        )

    notes += _rate_notes(recent)
    notes += NOTES
    if owed is None:
        notes.append(SAME_AMOUNT_NOTE)
    if matures_on is None:
        notes.append(NO_MATURITY_NOTE)
    outlook = outlook_for(known, recent, settings, matures_on)
    scenarios = tuple(
        _scenario(today, loan, facts, outlook, settings, owed or {}) for today in result.scenarios
    )
    return Forecast(on, None, published, age > OLD_AFTER, scenarios, tuple(notes))


def _rate_notes(recent: Sequence[Estimate]) -> list[str]:
    notes: list[str] = []
    for what, days in (
        ("looks wrong", [e for e in recent if e.doubtful]),
        ("is disputed", [e for e in recent if e.disputed and not e.doubtful]),
    ):
        if days:
            notes.append(
                f"The rupee rate {what} on {len(days)} of the {len(recent)} days in today's"
                " average, so these odds are less certain."
            )
    return notes


def outlook_for(
    known: Known, recent: Sequence[Estimate], settings: Settings, matures_on: date | None
) -> Outlook:
    longest = max(HORIZONS)
    last = recent[-1].dates.price_date
    # Every weekday after the last real close, including any between it and today.
    gap = (known.on - last).days + longest
    coming = [d for n in range(1, gap) if (d := last + timedelta(days=n)).weekday() < 5]
    dates = [e.dates.price_date for e in recent] + coming
    days = valuation_days(dates, known.on, longest)
    if matures_on is not None:
        days = [day for day in days if day.on <= matures_on]
    return Outlook(
        days=days,
        history=np.array([float(e.per_gram) for e in recent]),
        paths={model: make(known, len(coming), settings) for model, make in PATHS.items()},
        known=known,
        steps=len(coming),
    )


def _scenario(
    today: Scenario,
    loan: Loan,
    facts: Sequence[Fact],
    outlook: Outlook,
    settings: Settings,
    owed: Mapping[date, Decimal],
) -> ScenarioOdds:
    def stop(message: str) -> ScenarioOdds:
        return ScenarioOdds(today.rules, today, message, ())

    if today.message:
        return stop(today.message)
    if today.over_limit:
        return stop("This loan is already over its limit today. The top-up is shown, not odds.")
    lowest = lowest_prices(loan, facts, [day.on for day in outlook.days], today.rules, owed)
    if isinstance(lowest, str):
        return stop(lowest)
    models = tuple(_model(model, today.rules, lowest, outlook, settings) for model in Model)
    return ScenarioOdds(today.rules, today, None, models)


def lowest_prices(
    loan: Loan,
    facts: Sequence[Fact],
    days: Sequence[date],
    rules: RuleSet,
    owed: Mapping[date, Decimal],
) -> list[float] | str:
    """The 24 carat price per gram below which the loan is over, on each day, from loan.py."""
    if loan.net_weight is None or loan.purity is None:
        return "The net weight and purity are needed to value the gold from a price."
    own = [fact for fact in facts if fact.lender is loan.lender]
    amounts = sorted(owed.items())
    lowest: list[float] = []
    for on in days:
        amount = next((a for day, a in reversed(amounts) if day <= on), loan.outstanding)
        total = loan.borrower_total
        if total is not None and loan.repayment is not Repayment.BULLET:
            total += amount - loan.outstanding  # the total includes this loan
        # The value given does not matter: only the limit is read from the result.
        then = replace(
            loan,
            valued_on=on,
            outstanding=amount,
            borrower_total=total,
            gold=RupeeValues(single=Decimal(1)),
        )
        result = assess(then, own)
        if result.message:
            return f"On {_day(on)}: {result.message}"
        scenario = next((s for s in result.scenarios if s.rules is rules), None)
        if scenario is None or scenario.lowest_value is None:
            return (scenario and scenario.message) or f"We have no limit for {_day(on)}."
        with localcontext(prec=50):
            lowest.append(float(scenario.lowest_value * 24 / (loan.net_weight * loan.purity)))
    return lowest


def _model(
    model: Model, rules: RuleSet, lowest: list[float], outlook: Outlook, settings: Settings
) -> ModelOdds:
    paths, used, notes = outlook.paths[model], model, list[str]()
    if model is Model.FILTERED and isinstance(paths, str):
        other = outlook.paths[Model.CONSTANT]
        if not isinstance(other, str):
            notes.append(f"{paths} The odds of model {Model.CONSTANT} are used instead.")
            paths, used = other, Model.CONSTANT
    if isinstance(paths, str):
        return ModelOdds(model, used, paths, (), ())

    count = paths.shape[1]
    real = np.broadcast_to(outlook.history[:, None], (len(outlook.history), count))
    closes = np.concatenate([real, paths * outlook.history[-1]])
    over = over_limit(closes, outlook.days, lowest, rules)
    odds: list[Odds] = []
    for horizon in HORIZONS:
        days = outlook.days[:horizon]
        share = float(over[: len(days)].any(axis=0).mean())
        margin = None if used is Model.HISTORY else 196 * (share * (1 - share) / count) ** 0.5
        odds.append(Odds(horizon, days[-1].on, share, margin, in_words(share)))
    if len(outlook.days) < max(HORIZONS):
        notes.append(f"The loan matures on {_day(outlook.days[-1].on)}, so the odds stop there.")
    if used is Model.HISTORY:
        windows = past_windows(outlook.known, outlook.steps)
        separate = windows.separate(outlook.steps)
        notes.append(
            f"Based on {count} past periods, of which only {separate} do not overlap."
            f" {windows.removed} more were left out because a move in them is missing."
        )
        notes.append(HISTORY_NOTE)
        if separate < 100 and any(o.probability < 0.01 for o in odds):
            notes.append("There are too few separate periods to be sure of odds below 1 in 100.")
    if used is Model.FILTERED:
        notes.append(REDRAW_NOTE)
    return ModelOdds(model, used, None, tuple(odds), tuple(notes))


def in_words(probability: float) -> str:
    """Such as "about 3 in 10 (31%)". Never 0 or 100 per cent."""
    if probability < 0.01:
        return "less than 1 in 100 (under 1%)"
    if probability > 0.99:
        return "more than 99 in 100 (over 99%)"
    percent = round(probability * 100)
    if 0.095 <= probability < 0.95:
        return f"about {round(probability * 10)} in 10 ({percent}%)"
    return f"about {percent} in 100 ({percent}%)"


def _day(day: date) -> str:
    return f"{day.day} {day:%B} {day.year}"
