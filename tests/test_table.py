"""The saved table must say what forecast() says. Every price here is made up."""

import copy
import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any

import numpy as np
import pytest
from loans import FACTS
from made_up import book_of, random_prices

from goldloan import forecast as model
from goldloan import table
from goldloan.facts import Lender
from goldloan.forecast import (
    FINAL,
    OUR_PRICES,
    SHIPS,
    Floats,
    Known,
    Model,
    Settings,
    forecast,
    in_words,
    known_on,
    lowest_prices,
    over_limit,
)
from goldloan.loan import Loan, Purpose, Repayment, RuleSet
from goldloan.prices import Book
from goldloan.table import (
    LEVELS,
    RULES,
    Side,
    TableError,
    agrees,
    day_for,
    make,
    problems,
    read,
    tidy,
)

QUICK = replace(FINAL, paths=2_500)
WEDNESDAY, FRIDAY = date(2026, 12, 16), date(2026, 12, 18)
COMMIT = "a" * 40


def made(book: Book, on: date, settings: Settings = QUICK) -> dict[str, Any]:
    found = make(book, FACTS, settings, on=on, commit=COMMIT, h10_checked=True).table
    assert problems(found) == []
    return json.loads(json.dumps(found))


def a_loan(price: float, on: date, *, older: bool = True, **changes: Any) -> Loan:
    """Over its limit when 24 carat gold is below this price, under the older rules."""
    fields: dict[str, Any] = {
        "lender": Lender.NBFC,
        "sanctioned_on": date(2025, 6, 1) if older else date(2026, 6, 1),
        "valued_on": on,
        "repayment": Repayment.OTHER,
        "purpose": Purpose.CONSUMPTION,
        "outstanding": Decimal(f"{price * 10 * 0.75:.2f}"),
        "gold": OUR_PRICES,
        "net_weight": Decimal(10),
        "purity": Decimal(24),
    }
    return Loan(**(fields | changes))


@pytest.fixture
def same_paths(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """forecast() runs in full, but model A's paths are made once for each book, and B is off."""
    kept: dict[tuple[int, int], Floats | str] = {}

    def constant(known: Known, steps: int, settings: Settings) -> Floats | str:
        key = (hash(known.moves.tobytes()), steps)
        if key not in kept:
            kept[key] = model.constant_paths(known, steps, settings)
        return kept[key]

    monkeypatch.setitem(model.PATHS, Model.CONSTANT, constant)
    monkeypatch.setitem(model.PATHS, Model.HISTORY, lambda *_: "off")  # pyright: ignore
    yield


# The gate


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(10))
def test_a_thousand_random_loans_agree_with_forecast(seed: int, same_paths: None) -> None:
    """100 loans on each of 10 made-up books, each within 0.5 points on every period."""
    rng = np.random.default_rng(seed)
    prices = random_prices(300, seed, float(rng.uniform(0.003, 0.03)))
    if seed % 3 == 0:
        prices[-8:] = [p * float(rng.uniform(0.85, 1.15)) for p in prices[-8:]]
    published = WEDNESDAY + timedelta(days=int(rng.integers(0, 3)))
    book = book_of(prices, published)
    on = published + timedelta(days=int(rng.integers(0, 6)))
    found = made(book, on)
    last = float(known_on(book, on).estimates[-1].per_gram)
    inside = 0
    for _ in range(100):
        spread = float(rng.choice([0.02, 0.1, 0.4]))
        fall = float(rng.uniform(-0.1, 1)) * spread
        price = last * min(found["value_share"].values()) * (1 - fall)
        bullet = bool(rng.random() < 0.3)
        loan = a_loan(
            price,
            on,
            older=bool(rng.random() < 0.6),
            net_weight=Decimal(f"{rng.uniform(2, 90):.2f}"),
            purity=Decimal(int(rng.integers(18, 25))),
        )
        assert loan.net_weight and loan.purity
        fine = float(loan.net_weight * loan.purity) / 24
        owed = Decimal(f"{price * fine * float(rng.choice([0.75, 0.8, 0.85])):.2f}")
        loan = replace(loan, outstanding=owed)
        if bullet:
            loan = replace(loan, repayment=Repayment.BULLET, payable_at_maturity=owed)
        matures = on + timedelta(days=int(rng.integers(1, 120))) if rng.random() < 0.5 else None
        result = forecast(loan, book, FACTS, QUICK, on=on, matures_on=matures)
        assert result.message is None
        for name, rules in RULES.items():
            for scenario in (s for s in result.scenarios if s.rules is rules):
                lowest = lowest_prices(loan, FACTS, [on + timedelta(days=1)], rules, {})
                assert not isinstance(lowest, str)
                share = lowest[0] / last
                if scenario.today.over_limit:
                    assert read(found, name, 1, share).side is Side.OVER_TODAY
                    continue
                assert scenario.message is None
                for odds in scenario.models[0].odds:
                    reading = read(found, name, day_for(found, odds.until), share)
                    assert agrees(reading, odds.probability), (name, odds, reading, share)
                    inside += reading.side is Side.INSIDE
    assert inside > 60


@pytest.mark.slow
def test_the_settings_that_ship_agree_too() -> None:
    book = book_of(random_prices(300, 4, 0.014), WEDNESDAY)
    found = made(book, WEDNESDAY, FINAL)
    assert table.disagreements(found, book, FACTS, FINAL) == []


# Hand cases


def case_a() -> tuple[Book, float]:
    """22 closes in the last 30 days: 21 equal, then 100, with an average of 90."""
    level = (22 * 90 - 100) / 21
    before = [p * level / 10_000 for p in random_prices(278, 5, 0.015)]
    return book_of([*before, *[level] * 21, 100], WEDNESDAY), level


def test_hand_case_a_the_average_decides_both_rule_sets(same_paths: None) -> None:
    book, _ = case_a()
    found = made(book, WEDNESDAY)
    assert found["closes_in_average"] == 22
    assert found["average_share"] == pytest.approx(0.90, abs=1e-9)
    assert found["value_share"] == pytest.approx({"current": 0.90, "older": 0.90}, abs=1e-9)
    # Room is 2 / 90 = 2.22 per cent of the value, though the last close is 12 per cent higher up.
    assert (found["value_share"]["current"] - 0.88) / 0.90 == pytest.approx(0.0222, abs=1e-4)
    for name in RULES:
        assert read(found, name, 30, 0.901).side is Side.OVER_TODAY
        assert read(found, name, 30, 0.88).side is not Side.OVER_TODAY
    result = forecast(a_loan(88, WEDNESDAY), book, FACTS, QUICK, on=WEDNESDAY)
    older = next(s for s in result.scenarios if s.rules is RuleSet.OLDER)
    for odds in older.models[0].odds:
        assert agrees(read(found, "older", odds.days, 0.88), odds.probability)


def test_hand_case_b_a_loan_that_matures_on_day_45(same_paths: None) -> None:
    book, _ = case_a()
    found = made(book, WEDNESDAY)
    end = WEDNESDAY + timedelta(days=45)
    assert day_for(found, end) == 45
    result = forecast(a_loan(88, WEDNESDAY), book, FACTS, QUICK, on=WEDNESDAY, matures_on=end)
    older = next(s for s in result.scenarios if s.rules is RuleSet.OLDER)
    sixty = older.models[0].odds[1]
    assert sixty.until == end
    assert agrees(read(found, "older", 45, 0.88), sixty.probability)
    day_60 = read(found, "older", 60, 0.88).odds
    assert day_60 is not None and day_60 > sixty.probability + 0.03


# Jumps, where many paths share one price


def flat(on: date) -> Book:
    """Closes of exactly 100 for over 30 days, so a day with no new close leaves it at 100."""
    before = [p / 100 for p in random_prices(270, 6, 0.012)]
    return book_of([*before, *[100] * 30], on)


@pytest.mark.parametrize(
    ("on", "day", "share"),
    [
        (WEDNESDAY, 1, 0.97),  # one weekday, which has no close on a few paths
        (FRIDAY, 1, 0.97),  # Saturday: only Friday's close can be new
        (FRIDAY, 2, 0.97),  # Sunday: nothing new since Saturday
        (WEDNESDAY, 1, 0.5),  # no new close on most paths
        (FRIDAY, 2, 0.5),
        (WEDNESDAY, 30, 0.5),
    ],
)
def test_exactly_at_a_jump_gives_the_lower_odds(on: date, day: int, share: float) -> None:
    settings = replace(QUICK, close_share=share)
    book = flat(on)
    found = made(book, on, settings)
    end = on + timedelta(days=day)
    result = forecast(a_loan(100, on), book, FACTS, settings, on=on, matures_on=end)
    older = next(s for s in result.scenarios if s.rules is RuleSet.OLDER)
    assert older.today.over_limit is False
    lower = older.models[0].odds[0].probability
    reading = read(found, "older", day, 1.0)
    assert agrees(reading, lower)
    # Just above the price, every path that stayed at 100 is over as well.
    outlook, closes = table.simulate(known_on(book, on), settings)
    jump = {
        name: float(over_limit(closes, outlook.days[:day], [100.001] * day, rules).any(0).mean())
        for name, rules in RULES.items()
    }["older"]
    if share < 0.9 and day < 30:
        assert jump - lower > 0.25


def test_a_day_with_no_new_close_on_any_path_is_one_jump() -> None:
    row = tidy(np.full((1, len(LEVELS)), 2 / 3))[0].tolist()
    assert set(row) == {0.6666666666}
    one_day = {"value_share": {"older": 1.0}, "levels": list(LEVELS), "limits": {"older": [row]}}
    assert read(one_day, "older", 1, 2 / 3).side is Side.BELOW
    assert read(one_day, "older", 1, 2 / 3 + 1e-8).side is Side.ABOVE


def test_every_jump_reads_low_against_the_same_paths() -> None:
    """Moving averages, on a weekend: at each shared price, compare with the over-limit test."""
    settings = replace(QUICK, close_share=0.6)
    seen = 0
    for seed in range(3):
        book = book_of(random_prices(300, seed, 0.012), FRIDAY)
        found = made(book, FRIDAY, settings)
        found["value_share"] = {"current": 9, "older": 9}  # so that every price can be read
        outlook, closes = table.simulate(known_on(book, FRIDAY), settings)
        last = float(outlook.history[-1])
        for name, rules in RULES.items():
            for day in (1, 2, 3, 10):
                limits = found["limits"][name][day - 1]
                for price in {p for p, q in pairwise(limits) if p == q}:
                    over = over_limit(closes, outlook.days[:day], [price * last] * day, rules)
                    assert agrees(read(found, name, day, price), float(over.any(0).mean()))
                    seen += 1
    assert seen >= 12


# The ends


def test_the_ends_are_exact_and_never_stretched() -> None:
    assert LEVELS[0] == 0.01 and LEVELS[-1] == 0.99
    assert max(b - a for a, b in pairwise(LEVELS)) < 0.00401
    found = made(book_of(random_prices(300, 4, 0.014), WEDNESDAY), WEDNESDAY)
    limits = found["limits"]["older"][89]
    for share in (limits[0] - 0.0001, limits[0] * 0.5, 0.0001):
        reading = read(found, "older", 90, share)
        assert (reading.side, reading.odds) == (Side.BELOW, None)
        assert reading.text == "less than 1 in 100 (under 1%)" == in_words(0)
    assert read(found, "older", 90, limits[0] + 0.001).odds == pytest.approx(0.01, abs=0.004)
    high = copy.deepcopy(found)
    high["value_share"]["older"] = 9
    reading = read(high, "older", 90, limits[-1] + 0.0001)
    assert (reading.side, reading.odds) == (Side.ABOVE, None)
    assert reading.text == "more than 99 in 100 (over 99%)" == in_words(1)
    for day in (0, 91):
        with pytest.raises(TableError):
            read(found, "older", day, 0.9)


def test_more_room_or_fewer_days_never_raises_the_odds() -> None:
    found = made(book_of(random_prices(300, 9, 0.02), FRIDAY), FRIDAY)
    rank = {Side.BELOW: 0.0, Side.ABOVE: 1.0}
    for name in RULES:
        top = found["value_share"][name]
        odds = np.array(
            [
                [
                    r.odds if r.odds is not None else rank[r.side]
                    for share in (top * (0.6 + n / 150) for n in range(61))
                    for r in [read(found, name, day, share * (1 - 1e-8))]
                ]
                for day in range(1, 91)
            ]
        )
        assert (np.diff(odds, axis=1) >= -1e-12).all()
        assert (np.diff(odds, axis=0) >= -1e-12).all()


# Going stale


def test_the_dates_when_the_table_goes_stale() -> None:
    book = book_of(random_prices(300), FRIDAY)
    found = made(book, FRIDAY + timedelta(days=2))
    assert found["price_published_on"] == "2026-12-18" and found["last_close_date"] == "2026-12-17"
    assert found["prices_old_after"] == "2026-12-21" and found["no_odds_after"] == "2026-12-25"
    # The same days on which forecast() changes its answer.
    loan = a_loan(5000, FRIDAY)
    for day, old, stopped in ((21, False, False), (22, True, False), (25, True, False)):
        result = forecast(loan, book, FACTS, QUICK, on=date(2026, 12, day))
        assert (result.old, result.message is not None) == (old, stopped)
    assert forecast(loan, book, FACTS, QUICK, on=date(2026, 12, 26)).message
    with pytest.raises(TableError, match="too old"):
        made(book, date(2026, 12, 26))


# The table's own check


def test_the_check_finds_a_bad_table() -> None:
    good = made(book_of(random_prices(300), WEDNESDAY), WEDNESDAY)

    def broken(change: Any) -> list[str]:
        bad = copy.deepcopy(good)
        change(bad)
        return problems(bad)

    def swap(row: list[float]) -> None:
        row[3], row[200] = row[200], row[3]

    changes: list[Any] = [
        lambda t: t.pop("limits"),  # pyright: ignore
        lambda t: t.update(format=2),  # pyright: ignore
        lambda t: t.update(model=str(Model.FILTERED)),  # pyright: ignore
        lambda t: t.update(commit="unknown"),  # pyright: ignore
        lambda t: t.update(credit="Source: me"),  # pyright: ignore
        lambda t: t.update(h10_checked=False),  # pyright: ignore
        lambda t: t.update(no_odds_after="2027-12-23"),  # pyright: ignore
        lambda t: t.update(average_share=float("nan")),  # pyright: ignore
        lambda t: t["value_share"].update(current=1.0, older=1.0),  # pyright: ignore
        lambda t: t["limits"].pop("older"),  # pyright: ignore
        lambda t: t["limits"]["older"].pop(),  # pyright: ignore
        lambda t: t["limits"]["older"][5].pop(),  # pyright: ignore
        lambda t: swap(t["limits"]["current"][40]),  # pyright: ignore
        lambda t: t["limits"]["current"].reverse(),  # pyright: ignore
        lambda t: t["limits"]["older"][0].__setitem__(0, float("inf")),  # pyright: ignore
    ]
    for n, change in enumerate(changes):
        assert broken(change), n


def test_a_table_from_the_wrong_day_disagrees_with_forecast() -> None:
    book = book_of(random_prices(300, 4, 0.014), WEDNESDAY)
    other = made(book_of(random_prices(300, 4, 0.03), WEDNESDAY), WEDNESDAY)
    assert table.disagreements(other, book, FACTS, QUICK)


def test_it_names_the_model_that_ships_and_the_notes() -> None:
    book = book_of(random_prices(300), WEDNESDAY)
    found = made(book, WEDNESDAY)
    assert found["model"] == SHIPS and found["commit"] == COMMIT
    assert found["credit"].startswith("Source: nbp.pl.")
    assert any("not a promise" in note for note in found["notes"])
    unchecked = make(book, FACTS, QUICK, on=WEDNESDAY, commit=COMMIT, h10_checked=False).table
    assert table.NOT_CHECKED_NOTE in unchecked["notes"] and problems(unchecked) == []


def test_too_little_history_makes_no_table() -> None:
    with pytest.raises(TableError, match="Too little price history"):
        made(book_of(random_prices(200), WEDNESDAY), WEDNESDAY)
