"""Chooses the forecast's settings, on prices published by 31 December 2022 only.

Session 6 tests the models on 2023 to 2026, so nothing here may see those years. Every public
function that takes a book refuses one with later prices: it raises, and never trims quietly.

The rule, written before it was run. For each forecast date from 2016 to 2022, predict the
variance of gold's moves over the next 30 calendar days and score it with QLIKE, where lower is
better. A date is left out if a move in its 30 days is missing or ends after the cut-off.
- Model C: EWMA with the decay that scores best, unless GARCH(1,1) scores better with a 95 per
  cent block-bootstrap interval entirely above zero, and its Brier score is no worse.
- Model A: all past moves or the last 250, whichever scores better on the same dates.
- The Brier score is for falls of 5 and 10 per cent within 30 days, averaged.
- The lists of candidates are not widened after seeing the scores.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from numpy.typing import NDArray

from goldloan.forecast import Floats, daily_moves, ewma_variance, redraw_table, usable
from goldloan.prices import Book

CUTOFF = date(2022, 12, 31)
FIRST = date(2016, 1, 1)
DAYS = 30
DECAYS = (0.94, 0.97, 0.99)
VOLATILITY_MOVES: tuple[int | None, ...] = (None, 250)
FALLS = (0.05, 0.10)
BLOCK = 63  # trading days, about three times as long as the overlap between targets
RESAMPLES = 10_000
SEED = 20221231
PATHS = 20_000
GARCH = "GARCH(1,1)"
# GARCH's persistence is searched from 0.5 to 0.999, by the log of its distance from 1.
LOW_GAP, HIGH_GAP = math.log(0.001), math.log(0.5)


class LockedData(Exception):
    """The data for session 6's test was passed to a tuning function."""


def _locked(book: Book) -> None:
    late = [e.dates.published_on for e in book.estimates if e.dates.published_on > CUTOFF]
    if late:
        raise LockedData(
            f"{len(late)} prices were published after {CUTOFF}. They are kept for the test in"
            " session 6, so nothing may be tuned on them."
        )


# GARCH(1,1), fitted by a search for the most likely settings


@dataclass(frozen=True)
class Garch:
    long_run: float  # variance
    alpha: float
    beta: float

    @property
    def persistence(self) -> float:
        return self.alpha + self.beta

    def variance(self, moves: Floats) -> Floats:
        """The variance expected for each move, from earlier moves only, and for the next one."""
        result = np.empty(len(moves) + 1)
        now = self.long_run
        for i, move in enumerate(moves):
            result[i] = now
            if not np.isnan(move):
                now = (
                    self.long_run * (1 - self.persistence)
                    + self.alpha * float(move) ** 2
                    + self.beta * now
                )
        result[-1] = now
        return result

    def ahead(self, first: float, steps: int) -> float:
        """The total variance expected over the next steps, starting from the first one's."""
        fade = self.persistence ** np.arange(steps)
        return float(np.sum(self.long_run + fade * (first - self.long_run)))


def fit_garch(moves: Floats) -> Garch:
    """The long-run variance is the sample's; alpha and persistence come from a narrowing grid."""
    squares = usable(moves) ** 2
    long_run = float(np.mean(squares))
    alphas: Floats = np.linspace(0.005, 0.3, 30)
    gaps: Floats = np.linspace(LOW_GAP, HIGH_GAP, 30)
    alpha = gap = 0.0
    for _ in range(3):
        a, g = (grid.ravel() for grid in np.meshgrid(alphas, gaps))
        persistence = 1 - np.exp(g)
        beta = persistence - a
        allowed = beta >= 0
        a, g, beta, persistence = a[allowed], g[allowed], beta[allowed], persistence[allowed]
        now = np.full(len(a), long_run)
        misfit = np.zeros(len(a))
        base = long_run * (1 - persistence)
        for square in squares:
            misfit += np.log(now) + square / now
            now = base + a * square + beta * now
        best = int(np.argmin(misfit))
        alpha, gap = float(a[best]), float(g[best])
        step_a, step_g = float(alphas[1] - alphas[0]), float(gaps[1] - gaps[0])
        alphas = np.clip(np.linspace(alpha - step_a, alpha + step_a, 11), 0.001, 0.3)
        gaps = np.clip(np.linspace(gap - step_g, gap + step_g, 11), LOW_GAP, HIGH_GAP)
    return Garch(long_run, alpha, 1 - math.exp(gap) - alpha)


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
    gain: float  # best EWMA's QLIKE minus GARCH's; above zero means GARCH is better
    interval: tuple[float, float]
    decay: float
    volatility_moves: int | None
    garch_wins: bool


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


def compare(book: Book, *, with_garch: bool = True) -> Comparison:
    """Score every candidate once, and apply the rule above."""
    _locked(book)
    found, removed = targets(book)
    moves = daily_moves(book.estimates)
    published = [e.dates.published_on for e in book.estimates]

    variances = {ewma_name(d): ewma_variance(moves, d) for d in DECAYS}
    fits: dict[int, tuple[Garch, Floats]] = {}
    if with_garch:
        for year in sorted({t.on.year for t in found}):
            # Refitted each year on the moves published before it began.
            past = sum(day.year < year for day in published) - 1
            model = fit_garch(moves[:past])
            fits[year] = model, model.variance(moves)

    constant = [constant_name(count) for count in VOLATILITY_MOVES]
    names = [*variances, *([GARCH] if with_garch else []), *constant]
    scores: dict[str, list[float]] = {name: [] for name in names}
    misses: dict[str, list[float]] = {name: [] for name in names if name not in constant}
    draws = np.random.default_rng(SEED).random((DAYS, PATHS))
    for target in found:
        ahead = moves[target.start : target.end]
        steps, real = len(ahead), float(np.sum(ahead**2))
        lowest = float(np.min(np.cumsum(ahead)))
        for name, variance in variances.items():
            expected = float(variance[target.start])
            scores[name].append(qlike(real, expected * steps))
            misses[name].append(_miss(moves, variance, expected, target, lowest, draws))
        if with_garch:
            model, variance = fits[target.on.year]
            total = model.ahead(float(variance[target.start]), steps)
            scores[GARCH].append(qlike(real, total))
            misses[GARCH].append(_miss(moves, variance, total / steps, target, lowest, draws))
        past = usable(moves[: target.start])
        for count, name in zip(VOLATILITY_MOVES, constant, strict=True):
            expected = float(np.var(past[-count:] if count else past))
            scores[name].append(qlike(real, expected * steps))

    average = {name: float(np.mean(values)) for name, values in scores.items()}
    brier = {name: float(np.mean(values)) for name, values in misses.items()}
    decay = min(DECAYS, key=lambda d: average[ewma_name(d)])
    best = ewma_name(decay)
    gain, interval = float("nan"), (float("nan"), float("nan"))
    if with_garch:
        better_by = np.array(scores[best]) - np.array(scores[GARCH])
        gain, interval = float(np.mean(better_by)), block_interval(better_by)
    return Comparison(
        dates=len(found),
        removed=removed,
        first=found[0].on,
        last=found[-1].on,
        qlike=average,
        brier=brier,
        gain=gain,
        interval=interval,
        decay=decay,
        volatility_moves=min(VOLATILITY_MOVES, key=lambda c: average[constant_name(c)]),
        garch_wins=with_garch and interval[0] > 0 and brier[GARCH] <= brier[best],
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


def block_interval(values: Floats) -> tuple[float, float]:
    """A 95 per cent interval for the average, from resampled blocks of days in a row."""
    rng = np.random.default_rng(SEED)
    blocks = int(np.ceil(len(values) / BLOCK))
    running = np.concatenate([[0.0], np.cumsum(values)])
    sums = running[BLOCK:] - running[:-BLOCK]
    picks: NDArray[np.int64] = rng.integers(0, len(sums), (RESAMPLES, blocks))
    averages = sums[picks].sum(axis=1) / (blocks * BLOCK)
    low, high = np.percentile(averages, [2.5, 97.5])
    return float(low), float(high)


# Closes per weekday


def closes_per_weekday(book: Book) -> float:
    """The share of weekdays that have a close. A forecast has a new one every weekday."""
    _locked(book)
    dates: Sequence[date] = [e.dates.price_date for e in book.estimates]
    span = (dates[-1] - dates[0]).days
    weekdays = sum((dates[0] + timedelta(days=n)).weekday() < 5 for n in range(1, span + 1))
    return (len(dates) - 1) / weekdays
