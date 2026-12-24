"""The forecast. Every price here is made up."""

import math
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from loans import FACTS, D, loan
from made_up import book_of, duty, random_prices, weekdays

from goldloan.cli import forecast_report, main
from goldloan.facts import Lender
from goldloan.forecast import (
    AVERAGE_DAYS,
    BURN_IN,
    FINAL,
    HORIZONS,
    OUR_PRICES,
    SAME_AMOUNT_NOTE,
    TYPED_NOTE,
    Day,
    Floats,
    Forecast,
    Model,
    ModelOdds,
    Settings,
    constant_paths,
    daily_moves,
    ewma_variance,
    filtered_paths,
    forecast,
    history_paths,
    in_words,
    known_on,
    largest_fall,
    lowest_prices,
    normal_paths,
    over_limit,
    past_windows,
    valuation_days,
)
from goldloan.loan import (
    Close,
    ClosingPrices,
    Loan,
    Purpose,
    Repayment,
    RuleSet,
    TypedRate,
    assess,
)
from goldloan.prices import NO_PRICE, Book

ON = date(2026, 12, 23)
QUICK = Settings(volatility_moves=None, decay=0.94, close_share=0.967, paths=4_000)
FULL = replace(QUICK, paths=120_000)
CURRENT, OLDER = RuleSet.CURRENT, RuleSet.OLDER
LONG = book_of(random_prices(1500), ON)

# The reference tables: 24.8 per cent yearly volatility, time in days / 365. For tests only.
YEARLY = 0.248
FALLS = (0.05, 0.10, 0.15, 0.20)
CONTINUOUS = {
    30: (48.3, 14.6, 2.4, 0.2),
    60: (62.6, 31.0, 11.5, 3.0),
    90: (69.4, 41.3, 20.3, 7.8),
}
DAILY = {21: (41.2, 11.6, 1.8, 0.1), 42: (56.7, 27.3, 9.8, 2.4), 63: (64.4, 37.5, 17.9, 6.7)}


def gold_loan(cushion: float, **changes: Any) -> Loan:
    """100 g of 22 carat. Owes 75 per cent of its value at 10,000 a gram, less the cushion."""
    owed = D(round(100 * 10_000 * 22 / 24 * 0.75 * (1 - cushion)))
    fields: dict[str, Any] = {"net_weight": D(100), "purity": D(22), "valued_on": ON}
    return loan(str(owed), OUR_PRICES, **(fields | changes))


def run(cushion: float = 0.1, book: Book = LONG, on: date = ON, **options: Any) -> Forecast:
    changes = options.pop("changes", {})
    chosen = options.pop("settings", QUICK)
    return forecast(gold_loan(cushion, **changes), book, FACTS, chosen, on=on, **options)


def odds(found: Forecast, model: Model, rules: RuleSet = CURRENT) -> list[float]:
    return [o.probability for o in result(found, model, rules).odds]


def result(found: Forecast, model: Model, rules: RuleSet = CURRENT) -> ModelOdds:
    assert found.message is None, found.message
    (scenario,) = [s for s in found.scenarios if s.rules is rules]
    assert scenario.message is None, scenario.message
    return next(m for m in scenario.models if m.model is model)


# Reference tables


def test_continuous_formula() -> None:
    def normal(x: float) -> float:
        return math.erfc(-x / math.sqrt(2)) / 2

    for days, expected in CONTINUOUS.items():
        spread = YEARLY * math.sqrt(days / 365)
        drift = -(spread**2) / 2
        for fall, percent in zip(FALLS, expected, strict=True):
            low = math.log(1 - fall)
            chance = normal((low - drift) / spread) + math.exp(
                2 * drift * low / spread**2
            ) * normal((low + drift) / spread)
            assert round(100 * chance, 1) == percent


def test_daily_check_matches_the_reference_simulation() -> None:
    # The reference has a close on every step, so days with no close are switched off.
    step = YEARLY * math.sqrt(30 / 365 / 21)
    parts = [normal_paths(step, 63, 100_000, seed, share=1) for seed in range(4)]
    for steps, expected in DAILY.items():
        low = np.concatenate([part[:steps].min(axis=0) for part in parts])
        for fall, percent in zip(FALLS, expected, strict=True):
            assert 100 * np.mean(low < 1 - fall) == pytest.approx(percent, abs=0.4)


# Hand cases, with a window of 21 closes


def over_on(history: list[float], coming: list[float], limit: float, rules: RuleSet) -> list[int]:
    """The days on which the loan is over. Day 0 is today."""
    closes = np.array([*history, *coming], dtype=np.float64)[:, None]
    days = [Day(ON, n, n + 21) for n in range(len(coming) + 1)]
    over = over_limit(closes, days, [limit] * len(days), rules)
    return [int(n) for n in np.flatnonzero(over[:, 0])]


def test_hand_case_a_one_low_close() -> None:
    path = [89.0] + [100.0] * 25
    assert over_on([100.0] * 21, path, 90, CURRENT) == [1]
    assert over_on([100.0] * 21, path, 90, OLDER) == []


def test_hand_case_b_a_lasting_fall() -> None:
    path = [88.0] * 25
    assert over_on([100.0] * 21, path, 90, CURRENT)[0] == 1
    assert over_on([100.0] * 21, path, 90, OLDER)[0] == 18


def test_hand_case_c_the_average_is_already_low() -> None:
    history = [80.0] * 20 + [100.0]
    assert over_on(history, [], 85, CURRENT) == [0]
    assert sum(history) / 21 == pytest.approx(80.95, abs=0.005)


def test_hand_case_e_a_day_with_no_close() -> None:
    history = [100.0] * 20 + [88.0]
    assert over_on(history, [math.nan], 90, CURRENT) == [0, 1]
    assert over_on(history, [math.nan], 90, OLDER) == []
    # On day 1 the oldest 100 leaves: (19 x 100 + 88) / 20 = 99.40. Counting 88 twice would give
    # (19 x 100 + 2 x 88) / 21 = 98.86, so limits on each side of 99.40 tell them apart.
    assert over_on(history, [math.nan], 99.39, OLDER) == []
    assert over_on(history, [math.nan], 99.41, OLDER) == [1]


def test_hand_case_e_on_the_real_calendar() -> None:
    # 20 closes at 100 from 12 May 2026, then 88 on Tuesday 9 June. No close on the 10th.
    dates = weekdays(date(2026, 5, 12), 22)
    assert dates[-2:] == [date(2026, 6, 9), date(2026, 6, 10)]
    prices = np.array([100.0] * 20 + [88.0, math.nan])[:, None]
    # Valued on the 11th, 12 May is still inside the 30 days: (20 x 100 + 88) / 21 = 99.43.
    # Valued on the 12th, it has left: (19 x 100 + 88) / 20 = 99.40.
    days = valuation_days(dates, date(2026, 6, 10), 2)
    for limits, expected in (([99.42, 99.39], False), ([99.44, 99.41], True)):
        assert over_limit(prices, days, limits, OLDER)[:, 0].tolist() == [expected] * 2
    assert over_limit(prices, days, [90, 90], CURRENT).all()
    assert not over_limit(prices, days, [90, 90], OLDER).any()


def test_hand_case_d_exactly_at_the_limit() -> None:
    for rules in RuleSet:
        assert over_on([100.0] * 21, [90.0] * 40, 90, rules) == []


@pytest.mark.parametrize(
    ("first", "low", "closes"),
    [(1, 19, 22), (2, 19, 22), (3, 18, 21), (4, 17, 20), (5, 19, 22)],
)
def test_hand_case_b_on_the_real_calendar(first: int, low: int, closes: int) -> None:
    """The first close at 88 is on 1 to 5 June 2026, a Monday to a Friday."""
    start = date(2026, 6, first)
    dates = weekdays(date(2026, 4, 1), 120)
    prices = np.array([[88.0 if day >= start else 100.0] for day in dates])
    days = valuation_days(dates, start, 40)
    over = over_limit(prices, days, [90.0] * 40, OLDER)[:, 0]
    day = days[int(np.argmax(over))]
    assert day.last - day.first == closes
    assert int((prices[day.first : day.last] == 88).sum()) == low


# Agreement with loan.py


def test_average_days_are_those_in_the_facts() -> None:
    for fact in FACTS:
        if fact.id in ("gold-valuation-method", "older-gold-valuation-method"):
            assert isinstance(fact.value, dict)
            assert fact.value["average_days"] == AVERAGE_DAYS


OWN = {lender: [f for f in FACTS if f.lender is lender] for lender in Lender}


@pytest.mark.slow
@pytest.mark.parametrize("seed", range(10))
def test_agrees_with_loan_py(seed: int) -> None:
    """1,000 random loans and price paths, each with days that have no close.

    Checked on the days around each breach, and on others.
    """
    rng = np.random.default_rng(seed)
    checked = breaches = 0
    for _ in range(100):
        on = date(2026, 4, 1) + timedelta(days=int(rng.integers(0, 260)))
        dates = [d for n in range(-40, 90) if (d := on + timedelta(days=n)).weekday() < 5]
        level = 10_000 * np.exp(np.cumsum(rng.standard_normal(len(dates)) * 0.015))
        prices = [D(str(round(float(p), 2))) for p in level]
        # Missing days, some of them next to each other, before and after the forecast date.
        missing = {dates[int(n)] for n in rng.integers(0, len(dates) - 1, 8)}
        missing |= {dates[dates.index(day) + 1] for day in list(missing)[:2]}
        weight, purity = D(int(rng.integers(5, 200))), D(int(rng.choice([18, 20, 22, 24])))
        worth = float(weight * purity / 24) * float(level[len(level) // 3])
        amount = D(str(round(worth * float(rng.uniform(0.55, 0.85)), 2)))
        sanctioned = date(2025, 6, 1) if rng.random() < 0.5 else date(2026, 4, 1)
        one = loan(
            str(amount),
            OUR_PRICES,
            lender=Lender.NBFC if rng.random() < 0.5 else Lender.COMMERCIAL_BANK,
            sanctioned_on=sanctioned,
            valued_on=on,
            repayment=Repayment.BULLET if rng.random() < 0.3 else Repayment.OTHER,
            payable_at_maturity=(amount * D("1.04")).quantize(D("0.01")),
            net_weight=weight,
            purity=purity,
            agreement_limit=D(70) if rng.random() < 0.2 else None,
        )
        owed = {
            on + timedelta(days=n): (amount * (1 + D(n) / 3000)).quantize(D("0.01"))
            for n in (20, 50, 80)
        }
        days = valuation_days(dates, on, 90)
        closes = np.array(
            [[math.nan if d in missing else float(p)] for d, p in zip(dates, prices, strict=True)]
        )
        for rules in (CURRENT, OLDER) if sanctioned < date(2026, 4, 1) else (CURRENT,):
            lowest = lowest_prices(one, FACTS, [day.on for day in days], rules, owed)
            assert not isinstance(lowest, str), lowest
            over = over_limit(closes, days, lowest, rules)[:, 0]
            changes = np.flatnonzero(np.diff(over))[:2]
            places = {int(n) + k for n in changes for k in (0, 1)} | {
                int(n) for n in rng.integers(0, 90, 2)
            }
            for place in places:
                day = days[place].on
                known = tuple(
                    Close(d, D(24), p)
                    for d, p in zip(dates, prices, strict=True)
                    if d not in missing and 1 <= (day - d).days <= 35
                )
                then = replace(
                    one,
                    valued_on=day,
                    outstanding=next(
                        (a for d, a in sorted(owed.items(), reverse=True) if d <= day), amount
                    ),
                    gold=ClosingPrices(known),
                )
                found = assess(then, OWN[one.lender])
                (scenario,) = [s for s in found.scenarios if s.rules is rules]
                assert scenario.over_limit is not None, scenario.message
                assert scenario.over_limit == bool(over[place])
                checked += 1
                breaches += scenario.over_limit
    assert checked > 250
    assert breaches > 50


def test_a_flat_price_exactly_at_the_limit_is_not_over() -> None:
    flat = book_of([D(10_000)] * 1500, ON)
    exact = replace(gold_loan(0), purity=D(24), outstanding=D(750_000))
    found = forecast(exact, flat, FACTS, QUICK, on=ON)
    assert found.scenarios[0].today.over_limit is False
    assert odds(found, Model.HISTORY) == [0, 0, 0]
    # Prices that never move give model C nothing to scale, so model A is used.
    assert result(found, Model.FILTERED).used is Model.CONSTANT


# No trend


@pytest.mark.parametrize("make", [constant_paths, filtered_paths])
def test_the_expected_price_is_todays_price(make: Any) -> None:
    # Very volatile, with a strong past trend that must not be carried forward.
    rng = np.random.default_rng(3)
    moves: Floats = 0.002 + 0.03 * rng.standard_t(4, 1500)
    known = known_on(book_of([math.exp(level) for level in np.cumsum(moves)], ON), ON)
    paths: Floats = make(known, 64, replace(QUICK, paths=400_000))
    for step in (0, 20, 63):
        real = paths[step][~np.isnan(paths[step])]
        error = float(real.std()) / math.sqrt(len(real))
        assert abs(float(real.mean()) - 1) < 4 * error


@pytest.mark.parametrize("make", [constant_paths, filtered_paths])
def test_days_with_no_close_do_not_change_the_moves(make: Any) -> None:
    known = known_on(LONG, ON)
    every: Floats = make(known, 64, replace(QUICK, close_share=1))
    some: Floats = make(known, 64, QUICK)
    assert not np.isnan(every).any()
    closed = np.isnan(some)
    assert float(closed.mean()) == pytest.approx(1 - QUICK.close_share, abs=0.002)
    # Each real close is the last real one times that day's own draw.
    draws = np.diff(np.log(every), axis=0, prepend=0)
    kept: Floats = np.cumsum(np.where(closed, 0, draws), axis=0)
    assert np.allclose(np.log(some[~closed]), kept[~closed])


def test_every_draw_of_model_c_averages_one() -> None:
    from goldloan.forecast import filtered_table

    table = filtered_table(known_on(LONG, ON), QUICK)
    assert not isinstance(table, str)
    assert float(np.exp(table.moves).mean()) == pytest.approx(1, abs=1e-12)


# What each model may use


def test_nothing_after_the_forecast_date_is_used() -> None:
    on = date(2026, 6, 10)
    published = [e.dates.published_on for e in LONG.estimates]
    known = known_on(LONG, on)
    assert known.estimates[-1].dates.published_on == max(d for d in published if d <= on)
    assert len(known.moves) == len(known.estimates) - 1
    # The same answer whether or not the book goes on.
    short = Book(known.estimates, (), (), {}, {})
    sanctioned = {"sanctioned_on": date(2026, 5, 1)}
    assert run(0.4, on=on, changes=sanctioned) == run(0.4, short, on, changes=sanctioned)


def test_a_price_is_known_only_from_its_publication() -> None:
    last = LONG.estimates[-1].dates
    assert last.price_date < last.published_on
    before = known_on(LONG, last.published_on - timedelta(days=1))
    assert before.estimates[-1].dates.price_date < last.price_date


def test_history_uses_only_periods_that_had_ended() -> None:
    known = known_on(LONG, ON)  # a close on every weekday
    windows = past_windows(known, 64)
    assert len(windows.starts) == len(known.moves) - 64 + 1
    assert int(windows.starts[-1]) + 64 == len(known.moves)
    assert windows.separate(64) == len(known.moves) // 64
    paths = history_paths(known, 64, QUICK)
    assert not isinstance(paths, str)
    assert paths.shape == (64, len(windows.starts))
    assert paths[-1, -1] == pytest.approx(math.exp(float(known.moves[-64:].sum())))


def test_history_never_crosses_a_missing_move() -> None:
    known = known_on(book_of(random_prices(1500), ON, doubtful=range(700, 710)), ON)
    assert np.isnan(known.moves).sum() == 11  # those that start or end on the ten days
    windows = past_windows(known, 64)
    assert windows.removed == 64 + 10
    for start in windows.starts:
        assert not np.isnan(known.moves[start : start + 64]).any()
    assert (
        "74 more were left out"
        in result(
            run(book=book_of(random_prices(1500), ON, doubtful=range(700, 710))), Model.HISTORY
        ).notes[0]
    )


def test_history_keeps_past_holidays_in_place() -> None:
    prices = random_prices(1500)
    whole = book_of(prices, ON)
    gappy = Book(tuple(e for i, e in enumerate(whole.estimates) if i != 1000), (), (), {}, {})
    windows = past_windows(known_on(gappy, ON), 64)
    starts = windows.starts.tolist()
    assert 1000 not in starts  # a run starts only from a real close
    assert len(starts) == 1500 - 64 - 1
    assert windows.removed == 0
    run_from_990 = windows.factors[:, starts.index(990)]
    assert np.flatnonzero(np.isnan(run_from_990)).tolist() == [9]
    # Slot 1001 is two weekdays after the last close, and its price is the real one.
    assert run_from_990[10] == pytest.approx(prices[1001] / prices[990])
    assert run_from_990[-1] == pytest.approx(prices[1054] / prices[990])


def test_a_duty_change_is_not_a_move() -> None:
    before, after = duty(15), duty(6)
    prices = [D(100) * before.factor] * 5 + [D(100) * after.factor] * 5
    changed = book_of(prices, ON, duties=[before] * 5 + [after] * 5)
    assert np.allclose(daily_moves(changed.estimates), 0, atol=1e-12)


# Volatility


def test_a_days_own_move_does_not_shrink_it() -> None:
    moves = np.full(200, 0.01)
    moves[150] = -0.2
    variance = ewma_variance(moves, 0.94)
    assert np.isnan(variance[:BURN_IN]).all()
    assert variance[150] == pytest.approx(0.0001)
    assert variance[151] == pytest.approx(0.94 * 0.0001 + 0.06 * 0.04)


def test_a_missing_move_leaves_the_volatility_alone() -> None:
    moves = np.full(100, 0.01)
    moves[80] = np.nan
    variance = ewma_variance(moves, 0.94)
    assert variance[81] == variance[80]


def test_crashes_are_kept_whole_and_reported() -> None:
    # A calm past with one crash, then a wild present.
    rng = np.random.default_rng(8)
    moves = rng.standard_normal(1499) * np.where(np.arange(1499) < 1300, 0.004, 0.02)
    moves[600] = -0.08
    prices = 10_000 * np.exp(np.concatenate([[0.0], np.cumsum(moves)]))
    book = book_of([float(p) for p in prices], ON)
    found = largest_fall(known_on(book, ON), QUICK)
    assert found is not None
    assert found.from_day == found.real_day == book.estimates[601].dates.price_date
    assert found.real_fall == pytest.approx(100 * (1 - math.exp(-0.08)), abs=0.01)
    assert found.fall > 2 * found.real_fall


# Properties


def test_the_same_input_gives_the_same_answer() -> None:
    assert run() == run()


@given(
    seed=st.integers(0, 50),
    volatility=st.floats(0.001, 0.04),
    cushions=st.tuples(st.floats(0.001, 0.6), st.floats(0.001, 0.6)),
    on=st.dates(date(2026, 10, 1), ON),
)
@settings(max_examples=25, deadline=None)
def test_longer_is_never_safer_and_a_cushion_never_hurts(
    seed: int, volatility: float, cushions: tuple[float, float], on: date
) -> None:
    book = book_of(random_prices(1300, seed, volatility), ON)
    quick = replace(QUICK, paths=500)
    found = [run(c, book, on, settings=quick) for c in sorted(cushions)]
    for model in Model:
        per_loan: list[list[float]] = []
        for one in found:
            assert one.message is None
            (scenario,) = one.scenarios
            if scenario.message:
                assert scenario.today.over_limit
                per_loan.append([1.0] * 3)  # already over
            else:
                per_loan.append(odds(one, model))
        small, big = per_loan
        assert small == sorted(small)
        assert big == sorted(big)
        assert all(b <= s for s, b in zip(small, big, strict=True))


@given(
    outstanding=st.decimals(-5, 10**7, places=2) | st.just(Decimal("NaN")),
    weight=st.none() | st.decimals(-1, 500, places=2),
    purity=st.none() | st.decimals(0, 30, places=1),
    count=st.integers(0, 900),
    doubtful=st.sets(st.integers(0, 900)),
    on=st.dates(date(2026, 3, 1), date(2027, 2, 1)),
    matures_on=st.none() | st.dates(date(2026, 3, 1), date(2027, 6, 1)),
    owed=st.dictionaries(
        st.dates(date(2026, 12, 1), date(2027, 3, 1)),
        st.decimals(-5, 10**7, places=2),
        max_size=3,
    ),
    repayment=st.sampled_from(Repayment),
    purpose=st.sampled_from(Purpose),
)
@settings(max_examples=60, deadline=None)
def test_messy_input_gives_a_message_never_an_error(
    outstanding: Decimal,
    weight: Decimal | None,
    purity: Decimal | None,
    count: int,
    doubtful: set[int],
    on: date,
    matures_on: date | None,
    owed: dict[date, Decimal],
    repayment: Repayment,
    purpose: Purpose,
) -> None:
    messy = loan(
        "1",
        OUR_PRICES,
        sanctioned_on=date(2026, 2, 1),
        net_weight=weight,
        purity=purity,
        repayment=repayment,
        purpose=purpose,
    )
    messy = replace(messy, outstanding=outstanding)
    book = book_of(random_prices(count), ON, doubtful=sorted(doubtful)) if count else NOTHING
    found = forecast(
        messy,
        book,
        FACTS,
        replace(QUICK, paths=200),
        on=on,
        matures_on=matures_on,
        owed=owed,
    )
    assert found.message or found.scenarios
    for scenario in found.scenarios:
        assert scenario.message or len(scenario.models) == 3
        for one in scenario.models:
            assert one.message or len(one.odds) == len(HORIZONS)


NOTHING = Book((), (), (), {}, {})


def test_simulation_error_is_under_a_third_of_a_point() -> None:
    found = run(0.02, settings=FULL)
    for model in (Model.CONSTANT, Model.FILTERED):
        for one in result(found, model).odds:
            assert one.margin is not None
            assert one.margin < 0.3


# Loans


def test_older_loans_get_both_sets_of_odds() -> None:
    found = run(0.2, changes={"sanctioned_on": date(2025, 6, 1)})
    assert [s.rules for s in found.scenarios] == [CURRENT, OLDER]
    assert odds(found, Model.CONSTANT, OLDER) != odds(found, Model.CONSTANT, CURRENT)


def test_already_over_gives_the_top_up_and_no_odds() -> None:
    (scenario,) = run(-0.3).scenarios
    assert scenario.message is not None
    assert "already over" in scenario.message
    assert scenario.today.top_up
    assert scenario.models == ()


def test_one_rule_set_can_be_over_and_the_other_not() -> None:
    # The price has just fallen 10 per cent, so the average is still high.
    book = book_of([*random_prices(1499, volatility=0.002), 9_000.0], ON)
    found = run(0.05, book, changes={"sanctioned_on": date(2025, 6, 1)})
    now, older = found.scenarios
    assert now.today.over_limit
    assert not now.models
    assert not older.today.over_limit
    assert older.models


def test_bullet_loans_use_the_amount_at_maturity_and_stop_there() -> None:
    ends = ON + timedelta(days=45)
    bullet = {"repayment": Repayment.BULLET}
    owed = gold_loan(0.2).outstanding
    small = run(0.2, matures_on=ends, changes=bullet | {"payable_at_maturity": owed})
    large = run(0.2, matures_on=ends, changes=bullet | {"payable_at_maturity": owed * D("1.1")})
    for model in Model:
        less, more = result(small, model), result(large, model)
        assert [o.until for o in less.odds] == [ON + timedelta(days=30), ends, ends]
        assert less.odds[1].probability == less.odds[2].probability
        assert less.odds[0].probability < more.odds[0].probability
        assert any("matures on" in note for note in less.notes)
    without = run(0.2, changes=bullet).scenarios[0]
    assert without.message is not None
    assert "Enter the amount payable at maturity" in without.message


def test_a_growing_loan_has_higher_odds() -> None:
    still = run(0.15)
    owed = gold_loan(0.15).outstanding
    growing = run(0.15, owed={ON + timedelta(days=10): owed * D("1.05")})
    assert SAME_AMOUNT_NOTE in still.notes
    assert SAME_AMOUNT_NOTE not in growing.notes
    for model in Model:
        assert odds(growing, model)[0] > odds(still, model)[0]


def test_a_growing_loan_grows_the_borrowers_total() -> None:
    owed = gold_loan(0.15).outstanding
    same = {"borrower_total": owed}
    growing = {ON + timedelta(days=10): owed * D("1.05")}
    assert run(0.15, owed=growing, changes=same).scenarios[0].message is None


def test_a_loan_that_grows_into_a_lower_limit() -> None:
    small = loan(240_000, OUR_PRICES, net_weight=D(100), purity=D(24))
    days = [ON + timedelta(days=n) for n in (1, 2)]
    lowest = lowest_prices(small, FACTS, days, CURRENT, {days[1]: D(260_000)})
    assert lowest == pytest.approx([2400 / 0.85, 2600 / 0.80])


def test_income_loan_without_a_limit() -> None:
    (scenario,) = run(changes={"purpose": Purpose.INCOME}).scenarios
    assert scenario.message is not None
    assert "RBI sets no limit" in scenario.message


# Fallbacks


def test_a_typed_rate_has_no_odds() -> None:
    typed = replace(gold_loan(0.1), gold=TypedRate(D(9000), D(22)))
    assert forecast(typed, LONG, FACTS, QUICK, on=ON).message == TYPED_NOTE


def test_no_prices() -> None:
    assert run(book=NOTHING).message == NO_PRICE


def test_too_little_history_falls_back_step_by_step() -> None:
    middle = run(book=book_of(random_prices(700), ON))
    used = result(middle, Model.FILTERED)
    assert used.used is Model.CONSTANT
    assert "Too little price history" in used.notes[0]
    assert odds(middle, Model.FILTERED) == odds(middle, Model.CONSTANT)

    short = run(book=book_of(random_prices(200), ON))
    for model in Model:
        one = result(short, model)
        assert one.odds == ()
        assert one.message is not None
        assert "Too little price history" in one.message


def test_old_prices_are_dated_then_refused() -> None:
    assert not run().old
    old = run(on=ON + timedelta(days=5))
    assert old.old
    assert old.notes[0] == "Prices are old: the last good one was published 5 days ago."
    assert old.published_on == ON
    assert odds(old, Model.CONSTANT)[0] > odds(run(), Model.CONSTANT)[0]
    refused = run(on=ON + timedelta(days=8))
    assert refused.message is not None
    assert "too old for odds" in refused.message
    assert not refused.scenarios


def test_few_recent_prices() -> None:
    gappy = Book((*LONG.estimates[:-30], *LONG.estimates[-10:]), (), (), {}, {})
    message = run(book=gappy).message
    assert message is not None
    assert "only 10 closing prices" in message


def test_a_matured_loan() -> None:
    message = run(matures_on=ON).message
    assert message is not None
    assert "matured" in message


def test_a_doubtful_rate_is_mentioned() -> None:
    found = run(book=book_of(random_prices(1500), ON, doubtful=range(1495, 1500)))
    assert any("looks wrong on 5 of the" in note for note in found.notes)
    assert any(note.startswith("Source: nbp.pl") for note in found.notes)


@pytest.mark.parametrize(
    ("probability", "text"),
    [
        (0, "less than 1 in 100 (under 1%)"),
        (0.0099, "less than 1 in 100 (under 1%)"),
        (0.01, "about 1 in 100 (1%)"),
        (0.094, "about 9 in 100 (9%)"),
        (0.31, "about 3 in 10 (31%)"),
        (0.949, "about 9 in 10 (95%)"),
        (0.96, "about 96 in 100 (96%)"),
        (0.995, "more than 99 in 100 (over 99%)"),
        (1, "more than 99 in 100 (over 99%)"),
    ],
)
def test_wording(probability: float, text: str) -> None:
    assert in_words(probability) == text


def test_the_final_settings() -> None:
    """Typed in by hand. Session 6 may not change them after seeing its results."""
    assert (
        Settings(
            volatility_moves=250,
            decay=0.97,
            close_share=2522 / 2607,
            paths=120_000,
            seed=5,
            min_moves_a=250,
            min_separate_b=10,
            min_moves_c=750,
        )
        == FINAL
    )


def test_the_three_loan_report_shows_no_rupees() -> None:
    lines = forecast_report(LONG, list(FACTS), ON, QUICK)
    report = "\n".join(lines)
    for text in ("Loan 1", "Loan 2", "Loan 3", str(OLDER), "Largest one-day fall", "nbp.pl"):
        assert text in report
    assert report.count(Model.FILTERED + ": 30 days") == 4
    assert "₹" not in report
    assert "10000" not in report


def test_the_report_without_prices(tmp_path: Path) -> None:
    (line,) = forecast_report(NOTHING, list(FACTS), ON, QUICK)
    assert "no closing price" in line
    assert main(["forecast", "--data", str(tmp_path)]) == 0


def test_the_odds_have_not_changed_since_session_5() -> None:
    # Taken from session 5's code, before the backtest made one of its functions public.
    before = {
        Model.CONSTANT: [0.0155, 0.08775, 0.1745],
        Model.HISTORY: [0.0403899721448468, 0.15250696378830084, 0.23607242339832868],
        Model.FILTERED: [0.019, 0.092, 0.1695],
    }
    found = run()
    for model, expected in before.items():
        assert odds(found, model) == pytest.approx(expected, abs=1e-12)
