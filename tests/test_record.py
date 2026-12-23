"""The accuracy record: written once, filled in only when it is fair to. All prices are made up."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise

import pytest

from goldloan.duty import Rate
from goldloan.forecast import FINAL
from goldloan.prices import Book, Dates, Estimate, Method
from goldloan.record import RecordError, add_forecast, add_outcomes, missed_days, only_grew
from goldloan.table import RecordOdds

START = date(2026, 9, 1)  # a Tuesday
DAY_30 = START + timedelta(days=30)
ALL = [
    RecordOdds(rules, room, days, 0.123456789)
    for rules in ("current", "older")
    for room in (5, 10, 15, 20)
    for days in (30, 60, 90)
]


def recorded(on: date = START, record: str = "", odds: float | None = None) -> str:
    rows = [replace(o, odds=odds) for o in ALL] if odds is not None else ALL
    return add_forecast(record, rows, on=on, model="A", settings=FINAL, commit="c" * 40)


def book_to(
    newest: date,
    *,
    fall: date | None = None,
    doubtful: date | None = None,
    checked: bool = True,
    gap: str = "0.1",
) -> Book:
    """Flat prices published every weekday to newest, 12 per cent lower from the fall on."""
    days = [START - timedelta(days=70) + timedelta(days=n) for n in range(200)]
    days = [d for d in days if d.weekday() < 5 and d <= newest]
    estimates = tuple(
        Estimate(
            Dates(on, before, before, Method.NEW, False),
            Decimal(88 if fall and before >= fall else 100),
            Rate(Decimal(6), Decimal(0), Decimal(0), False, False),
            doubtful_by=Decimal(3) if before == doubtful else None,
        )
        for before, on in pairwise(days)
    )
    rates = {e.dates.rate_date: Decimal(gap) for e in estimates} if checked else {}
    return Book(estimates, (), (), {}, rates)


def outcomes(record: str, book: Book, today: date, before: str = "") -> list[list[str]]:
    text = add_outcomes(record, before, book, today=today)
    assert only_grew(before, text)
    return [line.split(",") for line in text.splitlines()[1:]]


def test_the_first_forecast_of_a_day_stands() -> None:
    first = recorded()
    assert first.count("\n") == 25
    assert ",0.123457," in first and "volatility_moves" in first and "c" * 40 in first
    assert recorded(record=first, odds=0.9) == first
    second = recorded(START + timedelta(days=1), first, 0.9)
    assert only_grew(first, second) and second.count("\n") == 49
    with pytest.raises(RecordError, match="after a later one"):
        recorded(START - timedelta(days=1), first)


def test_hand_case_d_no_outcome_on_day_29() -> None:
    record = recorded()
    day_29 = DAY_30 - timedelta(days=1)
    assert outcomes(record, book_to(day_29), day_29) == []
    # Prices cannot come from the future, but even then day 29 is too early.
    assert outcomes(record, book_to(DAY_30), day_29) == []
    found = outcomes(record, book_to(DAY_30), DAY_30)
    assert len(found) == 8 and {row[3] for row in found} == {"30"}
    assert {row[4] for row in found} == {"no"}


def test_day_30_without_a_price_yet_has_no_outcome() -> None:
    assert outcomes(recorded(), book_to(DAY_30 - timedelta(days=1)), DAY_30) == []


def test_what_happened_follows_the_real_prices() -> None:
    found = outcomes(recorded(), book_to(DAY_30, fall=date(2026, 9, 21)), DAY_30)
    yes = {(row[1], row[2]) for row in found if row[4] == "yes"}
    # The last close is 12 per cent lower. By day 30 the average is down by less than 5.
    assert ("current", "5") in yes and ("current", "10") in yes
    assert not {("current", "15"), ("current", "20"), ("older", "10")} & yes


def test_a_doubtful_price_in_the_period_is_left_out() -> None:
    for day in (START - timedelta(days=5), date(2026, 9, 21), DAY_30 - timedelta(days=1)):
        found = outcomes(recorded(), book_to(DAY_30, fall=date(2026, 9, 21), doubtful=day), DAY_30)
        assert {row[4] for row in found} == {"left out"}
        assert {row[5] for row in found} == {"the rupee rate is doubtful"}
    after = book_to(DAY_30 + timedelta(days=5), doubtful=DAY_30 + timedelta(days=1))
    assert {r[4] for r in outcomes(recorded(), after, DAY_30 + timedelta(days=5))} == {"no"}


def test_it_waits_for_the_exchange_rate_check_then_says_so() -> None:
    record = recorded()
    for book in (book_to(DAY_30 + timedelta(days=20), checked=False),
                 book_to(DAY_30 + timedelta(days=20), gap="0.9")):  # fmt: skip
        assert outcomes(record, book, DAY_30 + timedelta(days=14)) == []
        found = outcomes(record, book, DAY_30 + timedelta(days=15))
        assert len(found) == 8
        assert {row[5] for row in found} == {"the exchange rate was not fully checked"}


def test_an_outcome_is_written_once() -> None:
    record = recorded()
    first = add_outcomes(record, "", book_to(DAY_30), today=DAY_30)
    fell = book_to(DAY_30, fall=START + timedelta(days=5))
    assert add_outcomes(record, first, fell, today=DAY_30) == first


def test_prices_that_do_not_reach_back_fill_nothing() -> None:
    book = book_to(DAY_30)
    short = replace(book, estimates=book.estimates[-25:])
    assert outcomes(recorded(), short, DAY_30) == []


def test_missed_days_are_listed_and_not_filled() -> None:
    record = recorded(START + timedelta(days=3), recorded())
    days = [START + timedelta(days=n) for n in (-1, 0, 1, 3, 6, 7)]
    assert missed_days(record, days, START + timedelta(days=7)) == [
        START + timedelta(days=1),
        START + timedelta(days=6),
    ]
    assert missed_days("", days, START) == []


@pytest.mark.parametrize("text", ["nonsense\n", "forecast_date,rules\n", recorded()[:-5]])
def test_a_broken_record_stops_everything(text: str) -> None:
    with pytest.raises(RecordError):
        recorded(START + timedelta(days=9), text)
