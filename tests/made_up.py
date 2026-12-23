"""Made-up price books for the forecast tests. No real price is used."""

from collections.abc import Sequence
from datetime import date, timedelta
from decimal import Decimal

import numpy as np

from goldloan.duty import Rate
from goldloan.prices import Book, Dates, Estimate, Method


def duty(basic: int = 10) -> Rate:
    return Rate(Decimal(basic), Decimal(0), Decimal(0), False, False)


def weekdays(first: date, count: int) -> list[date]:
    days: list[date] = []
    while len(days) < count:
        if first.weekday() < 5:
            days.append(first)
        first += timedelta(days=1)
    return days


def book_of(
    prices: Sequence[float | Decimal],
    last: date,
    *,
    doubtful: Sequence[int] = (),
    duties: Sequence[Rate] | None = None,
) -> Book:
    """A price for each weekday up to last, each published on the next weekday."""
    dates: list[date] = []
    day = last
    while len(dates) < len(prices) + 1:
        if day.weekday() < 5:
            dates.append(day)
        day -= timedelta(days=1)
    dates.reverse()  # one extra day at the start, so that last is a publication day
    estimates = tuple(
        Estimate(
            dates=Dates(dates[i + 1], dates[i], dates[i], Method.OLD, False),
            per_gram=Decimal(str(price)),
            duty=duties[i] if duties else duty(),
            doubtful_by=Decimal(3) if i in doubtful else None,
            obtained_on=last,
        )
        for i, price in enumerate(prices)
    )
    return Book(estimates, (), (), {}, {})


def random_prices(count: int, seed: int = 1, volatility: float = 0.01) -> list[float]:
    """Ends at 10,000 rupees a gram."""
    moves = np.random.default_rng(seed).standard_normal(count) * volatility
    level = np.exp(np.cumsum(moves))
    return [float(price) for price in level / level[-1] * 10_000]
