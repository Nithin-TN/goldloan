"""The backtest. Every price here is made up."""

import subprocess
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pytest
from loans import FACTS, D, loan
from made_up import book_of, duty, random_prices, weekdays

from goldloan import backtest, backtest_run, cli
from goldloan.backtest import (
    BLOCK,
    METHODS,
    ROOMS,
    Case,
    Interval,
    Row,
    cases_on,
    decide,
    ended_dates,
    interval,
    odds_on,
    problem,
    resampled_places,
    rows_on,
    separate_falls,
    table_of,
    thin,
    usual_rates,
    value_of,
)
from goldloan.backtest_run import BacktestError
from goldloan.forecast import (
    FINAL,
    HORIZONS,
    OUR_PRICES,
    SHIPS,
    Floats,
    Model,
    forecast,
    known_on,
    over_limit,
    valuation_days,
)
from goldloan.loan import RuleSet
from goldloan.price_store import Row as Stored
from goldloan.prices import Book, Method, Series, Value

CURRENT, OLDER = RuleSet.CURRENT, RuleSet.OLDER
MONDAY = date(2024, 3, 4)
QUICK = replace(FINAL, paths=500)


def book_with(changes: dict[date, float], first: date, last: date, usual: float = 100) -> Book:
    """The usual price every weekday from first, except on the days given."""
    days = weekdays(first, (last - first).days)
    days = [day for day in days if day < last]
    return book_of([changes.get(day, usual) for day in days], last)


def outcome(book: Book, on: date, room: int = 5, method: RuleSet = CURRENT) -> list[bool]:
    return [
        next(c.over for c in cases_on(book, on, days) if c.room == room and c.method is method)
        for days in HORIZONS
    ]


# Hand cases


def test_hand_case_a_the_brier_score() -> None:
    on = [MONDAY, MONDAY + timedelta(days=1)]
    rows = [
        Row(Case(day, room, method, 30, over, over), (odds,) * 3)
        for day, odds, over in zip(on, (0.8, 0.3), (True, False), strict=True)
        for room in ROOMS
        for method in METHODS
    ]
    table = table_of(rows, 30)
    assert table.misses(CURRENT, 5).mean(axis=0) == pytest.approx([0.065] * 3)
    assert table.main_misses().mean(axis=0) == pytest.approx([0.065] * 3)


def test_hand_case_b_the_next_days_price_changes_only_the_outcome() -> None:
    prices = random_prices(1600, volatility=0.001)
    last = date(2024, 9, 2)
    book = book_of(prices, last)
    place = next(i for i, e in enumerate(book.estimates) if e.dates.published_on == MONDAY)
    crash = list(prices)
    crash[place + 1] *= 0.5  # published the day after the forecast date
    changed = book_of(crash, last)
    assert odds_on(changed, MONDAY, QUICK) == odds_on(book, MONDAY, QUICK)
    assert outcome(book, MONDAY) == [False] * 3
    assert outcome(changed, MONDAY) == [True] * 3
    # A price published on the forecast date does count.
    known = list(prices)
    known[place] *= 0.5
    assert odds_on(book_of(known, last), MONDAY, QUICK) != odds_on(book, MONDAY, QUICK)


def test_hand_case_c_an_unfinished_period_is_left_out() -> None:
    last = date(2026, 12, 23)
    fallen = {day: 50.0 for day in weekdays(date(2026, 11, 30), 18)}
    book = book_with(fallen, date(2019, 1, 1), last)
    # Already over, but its period is unfinished.
    assert cases_on(book, date(2026, 11, 24), 30)[0].over
    ends = {days: ended_dates(book, backtest.FIRST, days)[-1] for days in HORIZONS}
    assert ends == {30: date(2026, 11, 23), 60: date(2026, 10, 23), 90: date(2026, 9, 24)}
    for on, periods in ((date(2026, 11, 24), set[int]()), (date(2026, 11, 23), {30})):
        rows, left = rows_on(book, on, QUICK)
        assert {row.case.days for row in rows} | {one.days for one in left} == periods


def test_hand_case_d_over_on_day_31_only() -> None:
    low = {MONDAY + timedelta(days=30): 90.0}
    book = book_with(low, date(2023, 6, 1), date(2024, 9, 2))
    assert outcome(book, MONDAY) == [False, True, True]
    assert outcome(book, MONDAY, method=OLDER) == [False] * 3


@pytest.mark.parametrize("method", METHODS)
def test_hand_case_e_a_duty_cut_alone(method: RuleSet) -> None:
    days = weekdays(date(2024, 1, 1), 300)
    cut = [day >= date(2024, 7, 24) for day in days]
    book = book_of(
        [100 / 1.15 * (1.06 if new else 1.15) for new in cut],
        weekdays(date(2024, 1, 1), 301)[-1],
        duties=[duty(6) if new else duty(15) for new in cut],
    )
    on = date(2024, 7, 23)
    for days_ahead in HORIZONS:
        found = [c for c in cases_on(book, on, days_ahead) if c.method is method]
        assert [c.over for c in found] == [True, False, False, False]  # 7.83 per cent
        assert not any(c.over_without_duty for c in found)


def test_the_average_can_put_a_loan_over_when_no_close_does() -> None:
    before = [day for day in weekdays(MONDAY - timedelta(days=30), 20) if day < MONDAY]
    history = dict(zip(before, [100.0] * 10 + [78.0] * 9 + [92.0], strict=True))
    book = book_with(history, MONDAY - timedelta(days=30), date(2024, 9, 2), usual=88)
    known = np.array([float(e.per_gram) for e in known_on(book, MONDAY).estimates])
    assert value_of(known, CURRENT) == value_of(known, OLDER) == pytest.approx(89.7)
    for method in METHODS:
        assert outcome(book, MONDAY, method=method) == [True] * 3
        closes = np.array([*known, *[88.0] * 70])[:, None]
        days = valuation_days(weekdays(before[0], len(closes)), MONDAY, 30)
        over = over_limit(closes, days, [89.7 * 0.95] * 30, method)[:, 0]
        assert np.flatnonzero(over)[0] + 1 == 12


# Dates


def test_the_odds_are_those_the_product_gives() -> None:
    on = date(2026, 12, 23)
    book = book_of(random_prices(1500), on)
    closes = np.array([float(e.per_gram) for e in backtest.recent(known_on(book, on))])
    found = odds_on(book, on, QUICK)
    assert not isinstance(found, str)
    # Both limits are 75 per cent for this loan, which was sanctioned under the older rules.
    for method in METHODS:
        owed = D(round(100 * value_of(closes, method) * 22 / 24 * 0.75 * 0.9))
        gold = {"net_weight": D(100), "purity": D(22), "valued_on": on}
        asked = loan(str(owed), OUR_PRICES, sanctioned_on=date(2025, 6, 1), **gold)
        result = forecast(asked, book, FACTS, QUICK, on=on)
        scenario = next(s for s in result.scenarios if s.rules is method)
        assert scenario.message is None
        for i, model in enumerate(scenario.models):
            product = [o.probability for o in model.odds]
            ours = [found[method, 10, days][i] for days in HORIZONS]
            assert ours == pytest.approx(product, abs=1e-6)


def test_the_loans_limit_is_exactly_the_room_below_todays_value() -> None:
    known = {day: 100.0 for day in weekdays(MONDAY - timedelta(days=40), 28)}
    for close, over in ((95.0, False), (94.99, True)):
        book = book_with(known, MONDAY - timedelta(days=40), date(2024, 9, 2), usual=close)
        assert outcome(book, MONDAY) == [over] * 3


def test_a_doubtful_price_in_the_last_30_days_or_the_period_drops_the_date() -> None:
    book = book_of(random_prices(1500), date(2026, 12, 23), doubtful=[1000])
    bad = book.estimates[1000].dates.price_date
    for days in HORIZONS:
        dropped = [
            e.dates.published_on
            for e in book.estimates[500:1300]
            if problem(book, e.dates.published_on, days)
        ]
        assert all(-days < (on - bad).days <= 30 for on in dropped)
        assert (dropped[-1] - dropped[0]).days >= days + 26
    rows, left = rows_on(book, bad, QUICK)
    assert not rows and [one.days for one in left] == list(HORIZONS)
    assert left[0].why == "the rupee rate is doubtful"


def test_a_model_without_enough_history_loses_the_date_and_says_so() -> None:
    book = book_of(random_prices(400), date(2026, 12, 23))
    rows, left = rows_on(book, book.estimates[300].dates.published_on, QUICK)
    assert not rows and "Too little price history" in left[0].why


# Bootstrap


def test_the_bootstrap_draws_whole_blocks() -> None:
    places = resampled_places(999)
    assert places.shape == (10_000, 999)
    steps = np.diff(places, axis=1) % 999
    inside = np.arange(1, 999) % BLOCK != 0
    assert (steps[:, inside] == 1).all()
    assert np.bincount(places.ravel()).min() > 9_000  # every date counts about equally
    assert (places == resampled_places(999)).all()


def test_streaks_make_the_interval_wider() -> None:
    streaks: Floats = np.repeat(np.random.default_rng(1).random(16) < 0.3, 63).astype(float)
    whole = interval(streaks, resampled_places(len(streaks)))
    single = interval(streaks, resampled_places(len(streaks), block=1))
    assert whole.value == single.value == streaks.mean()
    assert whole.high - whole.low > 4 * (single.high - single.low)


# The decision


def made_up_rows(a: Floats, b: Floats, c: Floats, over: Floats) -> list[Row]:
    return [
        Row(
            Case(date(2023, 1, 1) + timedelta(days=i), room, method, 30, bool(over[i]), False),
            (float(a[i]), float(b[i]), float(c[i])),
        )
        for i in range(len(over))
        for room in ROOMS
        for method in METHODS
    ]


EVEN: Floats = np.tile([1.0, 0.0, 0.0, 0.0], 250)  # over a quarter of the time


def near(distance: float) -> Floats:
    """Odds that miss each outcome by this much, and are right on average only at 0."""
    return np.abs(EVEN - distance)


def always(odds: float) -> Floats:
    return np.full(1000, odds)


@pytest.mark.parametrize(
    ("a", "b", "c", "line", "ships"),
    [
        # C clearly better than both.
        (always(0.25), always(0.3), near(0.05), "CAB", "C"),
        # C better than A only: it does not qualify, and the better baseline ships.
        (always(0.25), near(0.01), near(0.05), "BA", "B"),
        # The same scores: no improvement, and the tie goes to A.
        (always(0.25), always(0.25), always(0.25), "AB", "A"),
        # The better baseline is too low, by 6 points, so the other one ships.
        (always(0.19), always(0.33), always(0.4), "AB", "B"),
        # 6 points too high is not unsafe.
        (always(0.31), always(0.4), always(0.5), "AB", "A"),
        # Nothing passes. C did not qualify, so it cannot step in although it is safe.
        (always(0.15), always(0.1), always(0.5), "AB", None),
    ],
)
def test_the_decision_rule(a: Floats, b: Floats, c: Floats, line: str, ships: str | None) -> None:
    found = decide(table_of(made_up_rows(a, b, c, EVEN), 30))
    assert "".join(m.value[0] for m in found.line) == line
    assert (found.ships.value[0] if found.ships else None) == ships
    assert found.qualifies == ("C" in line)


def test_c_does_not_qualify_when_the_interval_reaches_zero() -> None:
    better = np.where(np.arange(1000) < 60, near(0.0), always(0.25))
    found = decide(table_of(made_up_rows(always(0.25), always(0.25), better, EVEN), 30))
    assert found.over_a.value > 0 and found.over_a.low == 0
    assert not found.qualifies and found.ships is Model.CONSTANT


def test_a_qualified_c_that_is_unsafe_gives_way_to_a_baseline() -> None:
    # Always near, but 6 points too low on average.
    low = np.where(EVEN == 1, 0.76, 0.0)
    found = decide(table_of(made_up_rows(always(0.25), always(0.3), low, EVEN), 30))
    assert found.qualifies and found.line[0] is Model.FILTERED
    assert found.ships is Model.CONSTANT


def test_a_large_gap_that_could_be_chance_is_not_unsafe() -> None:
    gap = backtest.Gap(Model.CONSTANT, 5, Interval(-0.08, -0.2, 0.01))
    assert not gap.unsafe
    assert backtest.Gap(Model.CONSTANT, 5, Interval(-0.08, -0.2, -0.01)).unsafe
    assert not backtest.Gap(Model.CONSTANT, 5, Interval(-0.04, -0.045, -0.01)).unsafe


def test_only_the_main_loans_and_method_decide() -> None:
    rows = made_up_rows(always(0.25), always(0.3), near(0.05), EVEN)
    others = [
        row
        if row.case.method is CURRENT and row.case.room in (5, 10)
        else replace(row, odds=(0.9, 0.0, 0.5))
        for row in rows
    ]
    assert decide(table_of(others, 30)) == decide(table_of(rows, 30))


def test_a_table_with_a_missing_or_repeated_loan_is_refused() -> None:
    rows = made_up_rows(EVEN, EVEN, EVEN, EVEN)
    with pytest.raises(ValueError, match="missing"):
        table_of(rows[1:], 30)
    with pytest.raises(ValueError, match="twice"):
        table_of([*rows, rows[0]], 30)


# Reported beside it


def test_separate_falls() -> None:
    dates = [MONDAY + timedelta(days=n) for n in (0, 10, 30, 31, 50, 200)]
    over = np.ones(6)
    assert separate_falls(dates, over, 30) == [3, 2, 1]
    assert separate_falls(dates, np.zeros(6), 30) == []
    assert thin([3, 2, 1]) and not thin([2, 2, 2, 2]) and thin([1])


@pytest.mark.slow
def test_the_yardstick_refuses_later_prices() -> None:
    with pytest.raises(ValueError, match="2022-12-31"):
        usual_rates(book_of(random_prices(300), date(2023, 1, 2)))
    rates = usual_rates(book_of(random_prices(300), date(2022, 12, 30)))
    assert len(rates) == 24 and all(0 <= rate <= 1 for rate in rates.values())
    assert rates[CURRENT, 5, 30] <= rates[CURRENT, 5, 90]


def test_c_can_draw_a_fall_larger_than_any_real_one() -> None:
    # A crash from a calm time, then a wild one: the crash is scaled up to today.
    calm, wild = random_prices(1000, volatility=0.001), random_prices(400, volatility=0.02)
    calm[500:] = [price * 0.95 for price in calm[500:]]
    scale = calm[-1] / wild[0]
    book = book_of([*calm, *(price * scale for price in wild)], date(2026, 12, 23))
    found = backtest.excess_on(book, date(2026, 12, 23), QUICK)
    assert found and 0 < found.per_draw < 0.01 and found.per_draw < found.per_path < 0.2


# The run, the file and the locks


def small_run(workers: int = 1) -> tuple[Book, list[Row]]:
    book = book_of(random_prices(1500), date(2026, 12, 23))
    first = book.estimates[-75].dates.published_on
    return book, backtest_run.run(book, first, QUICK, workers=workers)[0]


@pytest.mark.slow
def test_the_saved_file_gives_the_same_rows_whatever_the_workers(tmp_path: Path) -> None:
    book, rows = small_run()
    assert rows == small_run(workers=2)[1]
    path = tmp_path / "results.csv"
    backtest_run.save(rows, path)
    assert backtest_run.load(path) == rows
    assert [p.name for p in tmp_path.iterdir()] == ["results.csv"]
    text = path.read_text()
    assert "," in text and not any(f"{e.per_gram:.2f}" in text for e in book.estimates)


@pytest.mark.slow
def test_the_report_has_no_price_and_the_coverage_no_score() -> None:
    book, rows = small_run()
    covered = "\n".join(backtest_run.coverage(rows, [backtest.Left(MONDAY, 30, "a reason")]))
    assert "a reason: 1" in covered and "%" not in covered and "0." not in covered
    # The report needs dates for every period.
    more = [replace(r, case=replace(r.case, days=d)) for r in rows for d in (60, 90)]
    rows = [r for r in rows if r.case.days == 30]
    more = [replace(r, case=replace(r.case, days=d)) for r in rows for d in (60, 90)]
    text = "\n".join(backtest_run.report([*rows, *more], book, None))
    assert "**Ships: " in text and "nan" not in text
    assert not any(f"{e.per_gram:.2f}" in text for e in book.estimates)


def test_a_damaged_results_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "results.csv"
    for text in ("", "a,b\n", ",".join(backtest_run.COLUMNS) + "\n2023-01-02,5,current,30,x\n"):
        path.write_text(text)
        with pytest.raises(BacktestError, match="cannot be read"):
            backtest_run.load(path)


def test_the_rehearsal_refuses_any_value_after_2022() -> None:
    def stored(series: Series, on: date) -> Stored:
        return Stored(series, Value(on, duty().basic), "x", on, "")

    good = [stored(series, date(2022, 12, 30)) for series in Series]
    backtest_run.check_rehearsal(good)
    for series in Series:
        with pytest.raises(BacktestError, match="1 stored values"):
            backtest_run.check_rehearsal([*good, stored(series, date(2023, 1, 1))])
    with pytest.raises(BacktestError, match="no stored prices"):
        backtest_run.check_rehearsal([])


def test_the_final_run_needs_committed_code_and_happens_once(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        who = ("-c", "user.name=x", "-c", "user.email=x@example.org", "-c", "commit.gpgsign=false")
        subprocess.run(["git", *who, *args], cwd=tmp_path, check=True, capture_output=True)

    results = tmp_path / "results.csv"
    with pytest.raises(BacktestError, match="git status failed"):
        backtest_run.check_final(results, tmp_path)
    git("init")
    (tmp_path / "code.py").write_text("1")
    with pytest.raises(BacktestError, match="uncommitted"):
        backtest_run.check_final(results, tmp_path)
    git("add", ".")
    git("commit", "-m", "x")
    assert len(backtest_run.check_final(results, tmp_path)) == 40
    results.write_text("")
    with pytest.raises(BacktestError, match="already been done"):
        backtest_run.check_final(results, tmp_path)


def test_the_command_explains_itself(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    here = ["--data", str(tmp_path)]
    assert cli.main(["backtest", "rehearse", *here]) == 1
    assert "no stored prices" in capsys.readouterr().err
    assert cli.main(["backtest", "final", "--results", "x.csv", *here]) == 1
    assert "always saves to the same file" in capsys.readouterr().err
    assert cli.main(["backtest", "score", "--results", str(tmp_path / "none.csv"), *here]) == 1
    assert "cannot be read" in capsys.readouterr().err


def test_the_rule_is_as_agreed() -> None:
    assert date(2023, 1, 1) == backtest.FIRST
    assert date(2019, 1, 1) == backtest.REHEARSAL_FIRST
    assert (ROOMS, backtest.MAIN_ROOMS, backtest.MAIN_DAYS) == ((5, 10, 15, 20), (5, 10), 30)
    assert (BLOCK, backtest.RESAMPLES, backtest.SEED) == (63, 10_000, 6)
    assert backtest.MAIN_METHOD is CURRENT and backtest.MARGIN == 0.05
    assert FINAL.paths == 120_000


def test_the_model_that_ships_is_the_one_the_saved_results_choose() -> None:
    rows = backtest_run.load(backtest_run.RESULTS)
    found = decide(table_of(rows, 30))
    assert found.ships is SHIPS
    # Typed in from the report.
    scores = [round(found.scores[model].value, 4) for model in Model]
    assert scores == [0.0641, 0.0763, 0.0707]
    assert len(rows) == (981 + 961 + 940) * 8


def test_uncertain_method_dates() -> None:
    book = book_of(random_prices(200), date(2026, 12, 23))
    odd = replace(book.estimates[100].dates, method=Method.UNCERTAIN)
    estimates = list(book.estimates)
    estimates[100] = replace(estimates[100], dates=odd)
    book = replace(book, estimates=tuple(estimates))
    on = odd.price_date
    assert backtest.uncertain_method(book, on, 30)
    assert backtest.uncertain_method(book, on + timedelta(days=30), 30)
    assert not backtest.uncertain_method(book, on + timedelta(days=31), 30)
    assert not backtest.uncertain_method(book, on - timedelta(days=30), 30)
