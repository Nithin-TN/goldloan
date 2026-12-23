"""Chooses the forecast's settings, on prices published by 31 December 2022 only.

Session 6 tests the models on 2023 to 2026, so nothing here may see those years. Every public
function that takes a book refuses one with later prices: it raises, and never trims quietly.

The rule, written before it was run. For each forecast date from 2016 to 2022, predict the
variance of gold's moves over the next 30 calendar days and score it with QLIKE, where lower is
better. A date is left out if a move in its 30 days is missing or ends after the cut-off.
- Model C: EWMA with the decay that scores best.
- Model A: all past moves or the last 250, whichever scores better on the same dates.
- The Brier score of model C's odds, for falls of 5 and 10 per cent within 30 days, is logged
  for each decay but decides nothing.
- The lists of candidates are not widened after seeing the scores.
GARCH(1,1) was dropped before the rule was run: see SESSION_LOG.md.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from goldloan.forecast import Floats, daily_moves, ewma_variance, redraw_table, usable
from goldloan.prices import Book

CUTOFF = date(2022, 12, 31)
FIRST = date(2016, 1, 1)
DAYS = 30
DECAYS = (0.94, 0.97, 0.99)
VOLATILITY_MOVES: tuple[int | None, ...] = (None, 250)
FALLS = (0.05, 0.10)
SEED = 20221231
PATHS = 20_000


class LockedData(Exception):
    """The data for session 6's test was passed to a tuning function."""


def _locked(book: Book) -> None:
    late = [e.dates.published_on for e in book.estimates if e.dates.published_on > CUTOFF]
    if late:
        raise LockedData(
            f"{len(late)} prices were published after {CUTOFF}. They are kept for the test in"
            " session 6, so nothing may be tuned on them."
        )


# The comparison


@dataclass(frozen=True)
class Target:
    """A forecast date: moves[:start] are known, and moves[start:end] are its next 30 days."""

    on: date
    start: int
    end: int


@dataclass(frozen=True)
class Comparison:
    dates: int  # forecast dates scored
    removed: int  # left out because a move is missing
    first: date
    last: date
    qlike: dict[str, float]
    brier: dict[str, float]
    closes: int  # after the first one
    weekdays: int  # after the first close, up to the last
    decay: float
    volatility_moves: int | None


def targets(book: Book) -> tuple[list[Target], int]:
    """Every forecast date with a complete 30 days, and how many a missing move removes."""
    _locked(book)
    estimates = book.estimates
    moves = daily_moves(estimates)
    price_dates = [e.dates.price_date for e in estimates]
    found: list[Target] = []
    removed = 0
    for i, estimate in enumerate(estimates):
        on = estimate.dates.published_on
        # On the last of the 30 days, the newest close is that of the day before.
        last = on + timedelta(days=DAYS - 1)
        if on < FIRST or price_dates[-1] < last:
            continue
        end = i
        while end < len(moves) and price_dates[end + 1] <= last:
            end += 1
        if np.isnan(moves[i:end]).any():
            removed += 1
        else:
            found.append(Target(on, i, end))
    return found, removed


def ewma_name(decay: float) -> str:
    return f"EWMA {decay}"


def constant_name(count: int | None) -> str:
    return f"constant, last {count}" if count else "constant, all"


def compare(book: Book) -> Comparison:
    """Score every candidate once, and apply the rule above."""
    _locked(book)
    found, removed = targets(book)
    moves = daily_moves(book.estimates)
    variances = {ewma_name(d): ewma_variance(moves, d) for d in DECAYS}
    constant = [constant_name(count) for count in VOLATILITY_MOVES]
    scores: dict[str, list[float]] = {name: [] for name in (*variances, *constant)}
    misses: dict[str, list[float]] = {name: [] for name in variances}
    draws = np.random.default_rng(SEED).random((DAYS, PATHS))
    for target in found:
        ahead = moves[target.start : target.end]
        steps, real = len(ahead), float(np.sum(ahead**2))
        lowest = float(np.min(np.cumsum(ahead)))
        for name, variance in variances.items():
            expected = float(variance[target.start])
            scores[name].append(qlike(real, expected * steps))
            misses[name].append(_miss(moves, variance, expected, target, lowest, draws))
        past = usable(moves[: target.start])
        for count, name in zip(VOLATILITY_MOVES, constant, strict=True):
            expected = float(np.var(past[-count:] if count else past))
            scores[name].append(qlike(real, expected * steps))

    average = {name: float(np.mean(values)) for name, values in scores.items()}
    closes, weekdays = closes_and_weekdays(book)
    return Comparison(
        dates=len(found),
        removed=removed,
        first=found[0].on,
        last=found[-1].on,
        qlike=average,
        brier={name: float(np.mean(values)) for name, values in misses.items()},
        closes=closes,
        weekdays=weekdays,
        decay=min(DECAYS, key=lambda d: average[ewma_name(d)]),
        volatility_moves=min(VOLATILITY_MOVES, key=lambda c: average[constant_name(c)]),
    )


def qlike(real: float, expected: float) -> float:
    ratio = real / expected
    return ratio - math.log(ratio) - 1


def _miss(
    moves: Floats, variance: Floats, today: float, target: Target, lowest: float, draws: Floats
) -> float:
    """The Brier score of model C's odds, averaged over the falls."""
    table = redraw_table(moves[: target.start], variance[: target.start + 1], today).moves
    picks = (draws[: target.end - target.start] * len(table)).astype(np.int64)
    low = np.min(np.cumsum(table[picks], axis=0), axis=0)
    limits = [math.log(1 - fall) for fall in FALLS]
    return sum((float(np.mean(low < x)) - (lowest < x)) ** 2 for x in limits) / len(limits)


# Closes per weekday


def closes_and_weekdays(book: Book) -> tuple[int, int]:
    """How many closes and weekdays follow the first close, up to the last one."""
    _locked(book)
    dates: Sequence[date] = [e.dates.price_date for e in book.estimates]
    span = (dates[-1] - dates[0]).days
    weekdays = sum((dates[0] + timedelta(days=n)).weekday() < 5 for n in range(1, span + 1))
    return len(dates) - 1, weekdays
