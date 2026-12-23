"""The price estimate. Every price here is made up."""

import re
import subprocess
from collections.abc import Sequence
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from goldloan.cli import check_report, latest_report
from goldloan.duty import BASIC, CESS, SURCHARGE, DutyTable
from goldloan.facts import Lender, load_facts
from goldloan.loan import ClosingPrices, Loan, Purpose, Repayment, assess
from goldloan.prices import (
    DISPUTED_NOTE,
    NEW_METHOD_NOTE,
    NO_PRICE,
    NOTES,
    OLDER_CESS_NOTE,
    REPEAT_NOTE,
    REPORTED_DUTY_NOTE,
    UNCERTAIN_DATE_NOTE,
    Book,
    Dates,
    Estimate,
    Flag,
    Kind,
    Method,
    Series,
    Value,
    build_book,
    closing_prices,
    dates_for,
    difference,
    doubtful_note,
    latest,
    rupees_per_gram,
)

FACTS = load_facts(Path(__file__).parent.parent / "facts", today=date(2026, 12, 23))
DUTY = DutyTable(FACTS)
D = Decimal
# Polish holidays that these tests cross. London was open on all of them.
POLISH_HOLIDAYS = {date(2013, 5, 1), date(2013, 5, 3), date(2025, 11, 11), date(2026, 6, 4)}


def working_days(first: date, last: date) -> list[date]:
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return [day for day in days if day.weekday() < 5 and day not in POLISH_HOLIDAYS]


def raw(
    first: date,
    last: date,
    *,
    gold: dict[date, str] | None = None,
    rupee: dict[date, str] | None = None,
    extra: dict[Series, list[Value]] | None = None,
    skip: Sequence[date] = (),
) -> dict[Series, list[Value]]:
    """Made-up data: gold wobbles a little around 500 zloty, and a rupee is 0.04 zloty."""
    data: dict[Series, list[Value]] = {series: [] for series in Series}
    for n, day in enumerate(d for d in working_days(first, last) if d not in skip):
        price = (gold or {}).get(day, str(500 + n % 3))
        data[Series.GOLD].append(Value(day, D(price)))
        data[Series.RUPEE].append(Value(day, D((rupee or {}).get(day, "0.04"))))
        data[Series.DOLLAR].append(Value(day, D(4)))
    for series, values in (extra or {}).items():
        data[series] += values
    return data


def book(first: date, last: date, **changes: object) -> Book:
    return build_book(raw(first, last, **changes), DUTY)  # pyright: ignore[reportArgumentType]


def published(found: Book, on: date) -> Estimate | None:
    return next((e for e in found.estimates if e.dates.published_on == on), None)


def flags(found: Book, kind: Kind) -> list[Flag]:
    return [flag for flag in found.flags if flag.kind is kind]


def paise(amount: Decimal) -> str:
    return str(amount.quantize(D("0.01"), rounding=ROUND_HALF_UP))


# Hand cases


@pytest.mark.parametrize(
    ("duty", "carat_24", "carat_22"),
    [
        ("0", "11574.27", "10609.75"),  # A
        ("6", "12268.72", "11246.33"),  # B
        ("15", "13310.41", "12201.21"),  # C
        ("10.75", "12818.50", "11750.29"),  # K
    ],
)
def test_dollar_cases(duty: str, carat_24: str, carat_22: str) -> None:
    # 4,000 dollars an ounce and 90 rupees a dollar. The zloty cancels out; 4 is any number.
    price = rupees_per_gram(4000 / D("31.1034768") * 4, D(4) / 90, D(duty))
    assert (paise(price), paise(price * 22 / 24)) == (carat_24, carat_22)


@pytest.mark.parametrize(
    ("duty", "carat_24", "carat_22"),
    [("0", "12500.00", "11458.33"), ("6", "13250.00", "12145.83"), ("15", "14375.00", "13177.08")],
)
def test_case_m_zloty(duty: str, carat_24: str, carat_22: str) -> None:
    price = rupees_per_gram(D(500), D("0.04"), D(duty))
    assert (paise(price), paise(price * 22 / 24)) == (carat_24, carat_22)


def test_the_estimate_joins_the_right_gold_rate_and_duty() -> None:
    on = date(2026, 8, 5)
    found = published(book(date(2026, 8, 3), date(2026, 8, 7), gold={on: "500"}), on)
    assert found is not None
    assert paise(found.per_gram) == "14375.00"
    assert paise(found.at(D(22))) == "13177.08"


def flat(first: date, last: date) -> dict[date, str]:
    return dict.fromkeys(working_days(first, last), "500")


@pytest.mark.parametrize(
    ("first", "last", "seen_on", "move"),
    [
        # D: price_date 23 to 24 July 2024. E: 12 to 13 May 2026.
        (date(2024, 7, 22), date(2024, 7, 26), date(2024, 7, 25), "-7.83"),
        (date(2026, 5, 11), date(2026, 5, 15), date(2026, 5, 14), "+8.49"),
    ],
)
def test_cases_d_and_e_duty_changes(first: date, last: date, seen_on: date, move: str) -> None:
    found = book(first, last, gold=flat(first, last))
    [flag] = flags(found, Kind.DUTY_CHANGE)
    assert flag.on == seen_on
    assert f"moved {move} per cent, or +0.00 without the duty change" in flag.text
    assert not flags(found, Kind.MOVE)


def test_case_l_a_duty_change_does_not_hide_a_bad_price() -> None:
    first, last = date(2024, 7, 22), date(2024, 7, 26)
    fallen = dict.fromkeys((date(2024, 7, 25), date(2024, 7, 26)), "450")
    found = book(first, last, gold=flat(first, last) | fallen)
    [change] = flags(found, Kind.DUTY_CHANGE)
    [move] = flags(found, Kind.MOVE)
    assert "moved -17.04 per cent, or -10.00 without the duty change" in change.text
    assert move.on == change.on and "-10.00 per cent without the duty change" in move.text
    price = published(found, date(2024, 7, 25))
    assert price is not None and paise(price.per_gram) == "11925.00"  # 450 / 0.04 x 1.06


def test_a_duty_change_that_cancels_a_price_move_still_flags_the_move() -> None:
    first, last = date(2024, 7, 22), date(2024, 7, 26)
    risen = dict.fromkeys((date(2024, 7, 25), date(2024, 7, 26)), "542")
    [move] = flags(book(first, last, gold=flat(first, last) | risen), Kind.MOVE)
    assert "+8.40 per cent without the duty change" in move.text


def test_case_g_two_sources() -> None:
    assert difference(D(100), D(101)) == difference(D(101), D(100)) == 1
    first, last = date(2026, 8, 3), date(2026, 8, 7)  # NBP says 100 rupees a dollar
    checks = {Series.H10: [Value(date(2026, 8, 4), D(101)), Value(date(2026, 8, 5), D("101.01"))]}
    found = book(first, last, extra=checks)
    assert [flag.on for flag in flags(found, Kind.DISAGREE)] == [date(2026, 8, 5)]
    assert list(found.rate_differences.values()) == [-1, D("-1.01")]
    assert "Over 1 per cent, kept: 1. Over 5 per cent, not used: 0." in "\n".join(
        check_report(found)
    )


@pytest.mark.parametrize("gap", ["1.05", "1.92", "5"])
def test_a_disputed_exchange_rate_is_flagged_and_the_price_is_kept(gap: str) -> None:
    friday = date(2026, 8, 7)
    checks = {Series.H10: [Value(date(2026, 8, 6), 100 + D(gap))]}
    found = book(date(2026, 8, 3), friday, gold={friday: "500"}, extra=checks)
    [flag] = flags(found, Kind.DISAGREE)
    assert flag.on == date(2026, 8, 6) and f"{D(gap):.2f} per cent apart" in flag.text
    price = published(found, friday)
    assert price is not None and paise(price.per_gram) == "14375.00"
    newest = latest(found, friday)
    assert newest.estimate == price and DISPUTED_NOTE in newest.notes
    loan = closing_prices(found, friday)
    assert date(2026, 8, 6) in {close.on for close in loan.prices.closes}
    assert DISPUTED_NOTE in loan.notes


def test_a_crash_is_never_dropped_for_a_disputed_rate() -> None:
    # The rupee loses 6 per cent in a day, and the other source sees only part of it.
    first, last = date(2026, 8, 3), date(2026, 8, 7)
    rates = {date(2026, 8, 5): "0.0376", date(2026, 8, 6): "0.0376", last: "0.0376"}
    checks = {Series.H10: [Value(date(2026, 8, 5), D("104"))]}
    data = raw(first, last, gold=flat(first, last), rupee=rates, extra=checks)
    found = build_book(data, DUTY)
    assert len(flags(found, Kind.DISAGREE)) == 1
    [move] = flags(found, Kind.MOVE)
    assert move.on == date(2026, 8, 6) and "+6.38 per cent" in move.text
    assert published(found, date(2026, 8, 6)) is not None
    assert len(found.estimates) == 4


def test_case_h_a_real_fall_is_flagged_kept_and_unchanged() -> None:
    first, last = date(2026, 8, 3), date(2026, 8, 7)
    fallen = dict.fromkeys((date(2026, 8, 6), date(2026, 8, 7)), "440")
    found = book(first, last, gold=flat(first, last) | fallen)
    [flag] = flags(found, Kind.MOVE)
    assert flag.on == date(2026, 8, 6) and "-12.00 per cent" in flag.text
    price = latest(found, last).estimate
    assert price is not None and paise(price.per_gram) == "12650.00"  # 440 / 0.04 x 1.15


# Dates


@pytest.mark.parametrize(
    ("published_on", "price_date", "rate_date", "method", "uncertain"),
    [
        # N: Monday after an ordinary weekend
        (date(2026, 8, 3), date(2026, 7, 31), date(2026, 7, 31), Method.NEW, False),
        # P: after Wednesday 1 May 2013, when Warsaw was closed and London open
        (date(2013, 5, 2), date(2013, 5, 1), date(2013, 4, 30), Method.OLD, False),
        # Q: Monday after Friday 3 May 2013, a Polish holiday
        (date(2013, 5, 6), date(2013, 5, 3), date(2013, 5, 2), Method.OLD, False),
        # The change of method: 5 November is the last old one, 14 November the first new one
        (date(2025, 11, 5), date(2025, 11, 4), date(2025, 11, 4), Method.OLD, False),
        (date(2025, 11, 6), date(2025, 11, 5), date(2025, 11, 5), Method.UNCERTAIN, False),
        (date(2025, 11, 12), date(2025, 11, 10), date(2025, 11, 10), Method.UNCERTAIN, True),
        (date(2025, 11, 13), date(2025, 11, 12), date(2025, 11, 12), Method.UNCERTAIN, False),
        (date(2025, 11, 14), date(2025, 11, 13), date(2025, 11, 13), Method.NEW, False),
        # Under the new method, after Thursday 4 June 2026, a Polish holiday
        (date(2026, 6, 5), date(2026, 6, 3), date(2026, 6, 3), Method.NEW, True),
    ],
)
def test_the_three_dates(
    published_on: date, price_date: date, rate_date: date, method: Method, uncertain: bool
) -> None:
    days = working_days(published_on - timedelta(days=14), published_on)
    expected = Dates(published_on, price_date, rate_date, method, uncertain)
    assert dates_for(published_on, days) == expected


@pytest.mark.parametrize(
    ("published_on", "duty"), [(date(2024, 7, 24), 15), (date(2024, 7, 25), 6)]
)
def test_case_o_duty_follows_price_date(published_on: date, duty: int) -> None:
    found = published(book(date(2024, 7, 22), date(2024, 7, 26)), published_on)
    assert found is not None and found.duty.total == duty


def test_the_rupee_rate_is_from_rate_date_not_published_on_or_later() -> None:
    on = date(2026, 8, 5)
    # Every day has its own rate, so using any other day's gives another answer.
    rates = dict(
        zip(
            working_days(date(2026, 8, 3), date(2026, 8, 7)),
            ("0.041", "0.040", "0.042", "0.043", "0.044"),
            strict=True,
        )
    )
    found = published(book(date(2026, 8, 3), date(2026, 8, 7), gold={on: "500"}, rupee=rates), on)
    assert found is not None and paise(found.per_gram) == "14375.00"


def test_no_rate_table_for_a_week_means_no_estimate() -> None:
    monday = date(2026, 8, 17)
    data = raw(date(2026, 8, 3), date(2026, 8, 7), extra={Series.GOLD: [Value(monday, D(500))]})
    found = build_book(data, DUTY)
    assert published(found, monday) is None
    assert "No nbp.pl rate table" in flags(found, Kind.NO_ESTIMATE)[-1].text


def test_a_missing_rupee_rate_is_never_replaced_by_an_older_one() -> None:
    data = raw(date(2026, 8, 3), date(2026, 8, 7))
    data[Series.RUPEE] = [v for v in data[Series.RUPEE] if v.on != date(2026, 8, 5)]
    found = build_book(data, DUTY)
    assert published(found, date(2026, 8, 6)) is None
    assert published(found, date(2026, 8, 7)) is not None
    assert [flag.on for flag in flags(found, Kind.MISSING)] == [date(2026, 8, 5)]


def test_two_prices_for_one_day_are_both_left_out() -> None:
    # A price published on a Saturday would belong to Friday, as Monday's does.
    saturday, monday = date(2013, 4, 13), date(2013, 4, 15)
    data = raw(date(2013, 4, 8), date(2013, 4, 19))
    data[Series.GOLD].append(Value(saturday, D(501)))
    found = build_book(data, DUTY)
    assert [flag.on for flag in flags(found, Kind.SHARED_DATE)] == [saturday, monday]
    assert published(found, saturday) is None and published(found, monday) is None
    closes = closing_prices(found, date(2013, 4, 19)).prices.closes
    assert date(2013, 4, 12) not in {close.on for close in closes}


def test_the_uncertain_days_are_flagged_and_kept() -> None:
    found = book(date(2025, 11, 3), date(2025, 11, 18))
    marked = flags(found, Kind.UNCERTAIN)
    days = {date(2025, 11, n) for n in (6, 7, 10, 12, 13)}
    assert {flag.on for flag in marked if "old or the new" in flag.text} == days
    assert [flag.on for flag in marked if "Polish holiday" in flag.text] == [date(2025, 11, 12)]
    assert days <= {e.dates.published_on for e in found.estimates}
    assert [(m.method, m.count) for m in found.moves] == [
        (Method.OLD, 1),
        (Method.UNCERTAIN, 4),
        (Method.NEW, 2),
    ]


def test_a_repeat_after_a_london_holiday_is_flagged_and_kept() -> None:
    # London was closed on Monday 6 May 2013. The dollar moved, so the zloty price did too.
    first, last = date(2013, 5, 2), date(2013, 5, 8)
    prices = {date(2013, 5, 6): "150.00", date(2013, 5, 7): "151.50", date(2013, 5, 8): "151.00"}
    data = raw(first, last, gold={date(2013, 5, 2): "149"} | prices)
    dollar = {date(2013, 5, 2): "3", date(2013, 5, 6): "3.03", date(2013, 5, 7): "3.03"}
    data[Series.DOLLAR] = [Value(on, D(rate)) for on, rate in dollar.items()]
    found = build_book(data, DUTY)
    assert [flag.on for flag in flags(found, Kind.REPEAT)] == [date(2013, 5, 7)]
    price = published(found, date(2013, 5, 7))
    assert price is not None and price.possible_repeat
    assert REPEAT_NOTE in latest(found, date(2013, 5, 7)).notes


# Checking raw values


def test_bad_values_are_listed_and_not_used() -> None:
    first, last = date(2026, 8, 3), date(2026, 8, 14)
    bad = {date(2026, 8, 5): "0", date(2026, 8, 6): "-500", date(2026, 8, 7): "NaN"}
    extra = {
        Series.GOLD: [
            Value(date(2026, 8, 11), D(777)),  # conflicts
            Value(date(2026, 8, 12), D(501)),  # the same again
        ]
    }
    found = book(first, last, gold=bad | {date(2026, 8, 12): "501"}, extra=extra)
    assert {flag.on for flag in flags(found, Kind.NOT_POSITIVE)} == set(bad)
    assert [flag.on for flag in flags(found, Kind.CONFLICT)] == [date(2026, 8, 11)]
    assert [flag.on for flag in flags(found, Kind.DUPLICATE)] == [date(2026, 8, 12)]
    used = {e.dates.published_on for e in found.estimates}
    assert used == {date(2026, 8, n) for n in (4, 10, 12, 13, 14)}


@pytest.mark.parametrize("wrong", ["5000", "50", "15551.74", "16.08"])  # 10x and 31x, both ways
def test_a_unit_mistake_outside_the_range_is_not_used(wrong: str) -> None:
    on = date(2026, 8, 5)
    found = book(date(2026, 8, 3), date(2026, 8, 7), gold={on: wrong})
    assert [flag.on for flag in flags(found, Kind.OUT_OF_RANGE)] == [on]
    assert published(found, on) is None


def test_a_jump_that_comes_back_loses_only_the_odd_days() -> None:
    gold = flat(date(2026, 8, 3), date(2026, 8, 14)) | {date(2026, 8, 5): "90"}
    found = book(date(2026, 8, 3), date(2026, 8, 14), gold=gold)
    assert [flag.on for flag in flags(found, Kind.UNIT)] == [date(2026, 8, 5)]


def test_a_jump_that_stays_loses_both_sides() -> None:
    first, last = date(2026, 8, 3), date(2026, 8, 7)
    gold = flat(first, last) | dict.fromkeys((date(2026, 8, 6), last), "90")
    found = book(first, last, gold=gold)
    assert len(flags(found, Kind.UNIT)) == 5
    assert latest(found, last).message == NO_PRICE


def test_gaps_say_whether_nbp_was_closed() -> None:
    closed = [date(2026, 8, n) for n in (5, 6, 7)]
    data = raw(date(2026, 8, 3), date(2026, 8, 14), skip=closed)
    [gold, rupee] = flags(build_book(data, DUTY), Kind.GAP)
    assert gold.on == rupee.on == date(2026, 8, 10)
    assert "6 days after 2026-08-04" in gold.text and "it was closed" in gold.text

    data = raw(date(2026, 8, 3), date(2026, 8, 14))
    data[Series.GOLD] = [v for v in data[Series.GOLD] if v.on not in closed]
    [gold] = flags(build_book(data, DUTY), Kind.GAP)
    assert "3 days in between, so values are missing" in gold.text


def test_an_ordinary_weekend_is_not_a_gap() -> None:
    assert not flags(book(date(2026, 8, 3), date(2026, 8, 28)), Kind.GAP)


def test_the_same_price_three_times_is_flagged_once() -> None:
    first, last = date(2026, 8, 3), date(2026, 8, 7)
    found = book(first, last, gold=flat(first, last))
    gold = [flag for flag in flags(found, Kind.SAME_PRICE) if flag.series is Series.GOLD]
    assert [flag.on for flag in gold] == [date(2026, 8, 5)]


def test_a_big_move_without_an_estimate_is_still_flagged() -> None:
    first, last = date(2026, 8, 3), date(2026, 8, 7)
    data = raw(first, last, gold=flat(first, last) | {last: "400"})
    data[Series.RUPEE] = [v for v in data[Series.RUPEE] if v.on != date(2026, 8, 6)]
    [flag] = flags(build_book(data, DUTY), Kind.MOVE)
    assert flag.on == last and "-20.00 per cent in zloty" in flag.text


def test_the_2018_step_is_called_possibly_not_real() -> None:
    [flag] = flags(book(date(2018, 1, 30), date(2018, 2, 7)), Kind.DUTY_CHANGE)
    assert "from 10 to 10.3 per cent" in flag.text and "possibly not real" in flag.text


# Duty


def test_a_missing_duty_part_gives_no_estimate_never_zero() -> None:
    day = date(2026, 8, 5)
    for part in (BASIC, CESS, SURCHARGE):
        message = DutyTable([f for f in FACTS if f.id != part]).on(day)
        assert message == f"The duty facts have no {part}."
        # A gap between two versions
        without = [f for f in FACTS if f.id != part or not f.starts <= date(2022, 8, 1) <= f.ends]
        assert DutyTable(without).on(date(2022, 8, 1)) == f"We have no {part} for 2022-08-01."
    assert DUTY.on(date(2012, 1, 16)) == f"We have no {BASIC} for 2012-01-16."

    empty = build_book(raw(date(2026, 8, 3), date(2026, 8, 7)), DutyTable([]))
    assert not empty.estimates
    assert latest(empty, date(2026, 8, 7)).message == NO_PRICE


# Fallbacks


def test_no_prices_at_all() -> None:
    empty = build_book({}, DUTY)
    assert latest(empty, date(2026, 8, 7)).message == NO_PRICE
    assert latest_report(empty, date(2026, 8, 7)) == [NO_PRICE]
    assert closing_prices(empty, date(2026, 8, 7)).prices == ClosingPrices(())
    assert check_report(empty)


@pytest.mark.parametrize(("days_later", "old"), [(0, False), (3, False), (4, True), (30, True)])
def test_prices_are_old_after_three_days(days_later: int, old: bool) -> None:
    friday = date(2026, 8, 7)
    found = latest(book(date(2026, 8, 3), friday), friday + timedelta(days=days_later))
    assert found.old is old
    assert any("Prices are old" in note for note in found.notes) is old
    assert found.estimate is not None and found.estimate.dates.published_on == friday


def test_a_bad_newest_price_falls_back_to_the_last_good_one() -> None:
    friday = date(2026, 8, 7)
    found = latest(book(date(2026, 8, 3), friday, gold={friday: "5000"}), friday)
    assert found.estimate is not None
    assert found.estimate.dates.published_on == date(2026, 8, 6)
    assert "published on 2026-08-07 is not used" in found.notes[0]


def rate_gaps(first: date, gaps: Sequence[str]) -> dict[Series, list[Value]]:
    """H.10 rates that put NBP's 100 rupees a dollar above (+) or below (-) by each gap."""
    days = working_days(first, first + timedelta(days=100))
    return {
        Series.H10: [
            Value(day, 100 / (1 + D(gap) / 100) if D(gap) > 0 else 100 * (1 - D(gap) / 100))
            for day, gap in zip(days, gaps, strict=False)
            if gap != "none"
        ]
    }


def test_a_six_week_drift_is_labelled_from_edge_to_edge() -> None:
    # It rises and falls through the 0.5 edge, with a day H.10 is missing in the middle.
    gaps = ["0.4", "0.6", "0.9", *["2"] * 12, "none", "4.4", *["2"] * 12, "0.9", "0.6", "0.4", "0"]
    first, last = date(2026, 8, 3), date(2026, 9, 25)
    days = working_days(first, last)
    # The rate snaps back at the end, as it did in December 2021: a fall that never happened.
    back = {d: "0.0416" for d in days if d >= days[len(gaps) - 2]}
    checks = rate_gaps(first, gaps)
    checks[Series.H10] = [
        Value(v.on, v.amount / (D("1.04") if v.on in back else 1)) for v in checks[Series.H10]
    ]
    data = raw(first, last, gold=flat(first, last), rupee=back, extra=checks)
    found = build_book(data, DUTY)

    labelled = [e.dates.rate_date for e in found.estimates if e.doubtful]
    assert labelled == days[1 : len(gaps) - 2]
    assert len(flags(found, Kind.DOUBTFUL)) == len(labelled) == 30
    assert paise(max(e.per_gram for e in found.estimates if e.doubtful)) == "14375.00"

    # No daily move starts or ends on a doubtful day, and none jumps over them.
    [moves] = found.moves
    assert moves.count == len(found.estimates) - 1 - (30 + 1)
    assert moves.largest == 0

    inside = labelled[10] + timedelta(days=4)
    for notes in (latest(found, inside).notes, closing_prices(found, inside).notes):
        assert doubtful_note(D("4.4")) in notes and DISPUTED_NOTE not in notes
    assert "by up to about 4 per cent" in doubtful_note(D("4.4"))
    marked = closing_prices(found, inside)
    assert set(marked.doubtful) == {
        c.on for c in marked.prices.closes if days[1] <= c.on <= days[len(gaps) - 3]
    }
    assert "Rupee rate doubtful: 30 estimates" in "\n".join(check_report(found))


@pytest.mark.parametrize(
    ("gaps", "labelled"),
    [
        (["2"] * 4, 0),
        (["2"] * 5, 5),
        (["-2"] * 5, 5),
        (["2", "2", "none", "2", "2", "2"], 6),  # five checked days
        (["2", "2", "none", "2", "2"], 0),  # four checked days
        (["2", "2", "-2", "2", "2"], 0),
        (["2", "2", "2", "-2", "-2"], 0),
        (["1"] * 9, 0),  # never over 1
        (["2", "2", "0.9", "2", "2", "2"], 0),  # never five over 1 running
        (["0.49", "0.51", *["2"] * 5, "0.51", "0.49"], 7),
        (["-0.6", *["2"] * 5, "-0.6"], 5),
        # August 2013, from the 23rd to the 30th, with rounded gaps
        (["1.89", "0.3", "0.3", "-1.05", "1.92", "1.48"], 0),
    ],
)
def test_what_makes_a_rupee_rate_doubtful(gaps: list[str], labelled: int) -> None:
    first = date(2026, 8, 3)
    found = book(first, date(2026, 8, 28), extra=rate_gaps(first, gaps))
    assert sum(e.doubtful for e in found.estimates) == labelled


def test_rates_over_five_per_cent_apart_are_not_used() -> None:
    friday = date(2026, 8, 7)
    checks = {Series.H10: [Value(date(2026, 8, 6), D("105.01"))]}
    found = latest(book(date(2026, 8, 3), friday, extra=checks), friday)
    assert found.estimate is not None
    assert found.estimate.dates.published_on == date(2026, 8, 6)
    assert "probably a data error" in found.notes[0]


def test_every_result_credits_its_source_with_both_dates() -> None:
    first, friday = date(2026, 8, 3), date(2026, 8, 7)
    data = {
        series: [Value(v.on, v.amount, date(2026, 8, 10)) for v in found]
        for series, found in raw(first, friday).items()
    }
    found = build_book(data, DUTY)
    line = (
        "Source: nbp.pl. Data published 07.08.2026, obtained 10.08.2026."
        " Processed by us: converted to rupees, with import duty added."
    )
    assert line in latest(found, friday).notes
    assert line in closing_prices(found, friday).notes
    shown = "\n".join(latest_report(found, friday))
    assert line in shown and "Gold price of 2026-08-06" in shown


def test_nothing_shown_uses_the_banks_full_name() -> None:
    source = Path(__file__).parent.parent / "src" / "goldloan"
    for name in ("prices.py", "cli.py", "price_store.py"):
        assert "Narodowy" not in (source / name).read_text(encoding="utf-8")
    shown = "\n".join(latest_report(book(date(2026, 8, 3), date(2026, 8, 7)), date(2026, 8, 7)))
    assert "Bank" not in shown


# In English or Polish, with any ending, and across a line break
FULL_NAME = re.compile(r"national\s+bank\s+of\s+poland|narodow\w*\s+bank\w*\s+polsk\w*", re.I)


def test_no_document_or_code_uses_the_banks_full_name() -> None:
    """It is a trademark that needs consent. Only this file may hold it, to look for it."""
    root = Path(__file__).parent.parent
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root, check=True, capture_output=True, text=True,
    ).stdout.splitlines()  # fmt: skip
    texts = {
        name: (root / name).read_bytes().decode("utf-8", "ignore")
        for name in listed
        if (root / name).is_file() and root / name != Path(__file__)
    }
    assert {"README.md", "NOTICE", "docs/build-plan.md", "src/goldloan/prices.py"} <= set(texts)
    assert [name for name, text in texts.items() if FULL_NAME.search(text)] == []
    for written in (
        "National Bank\nof Poland",
        "Narodowy Bank Polski",
        "Narodowego Banku Polskiego",
    ):
        assert FULL_NAME.search(written)


def test_the_estimate_says_what_it_is_for() -> None:
    assert "for testing and learning" in NOTES[0] and "not a market price" in NOTES[0]


def test_every_result_carries_its_limits() -> None:
    old = latest(book(date(2013, 4, 8), date(2013, 4, 12)), date(2013, 4, 12)).notes
    assert set(NOTES) | {OLDER_CESS_NOTE} == set(old[1:])
    new = closing_prices(book(date(2026, 5, 25), date(2026, 6, 12)), date(2026, 6, 12)).notes
    assert set(NOTES) | {NEW_METHOD_NOTE, REPORTED_DUTY_NOTE, UNCERTAIN_DATE_NOTE} == set(new[1:])


def test_the_check_report_holds_no_prices() -> None:
    first, last = date(2026, 5, 4), date(2026, 6, 30)
    data = raw(first, last, gold={date(2026, 6, 10): "654.32", date(2026, 6, 16): "9876.54"})
    found = build_book(data, DUTY)
    report = "\n".join(check_report(found))
    for estimate in found.estimates:
        assert f"{estimate.per_gram:.0f}" not in report
    for value in data[Series.GOLD]:
        assert str(value.amount) not in report.replace("-", " ").split()
    assert "654.32" not in report and "9876.54" not in report


# Loan maths


@pytest.mark.parametrize(
    ("valued_on", "newest", "newest_published"),
    [
        # Monday: Friday's price, published that morning. A Friday price is not there on Friday.
        (date(2026, 8, 3), date(2026, 7, 31), date(2026, 8, 3)),
        (date(2026, 7, 31), date(2026, 7, 30), date(2026, 7, 31)),
        # Sunday: Friday's price is not out yet, so Thursday's is the newest.
        (date(2026, 8, 2), date(2026, 7, 30), date(2026, 7, 31)),
        # The day after a Polish holiday, by the old method and the new one
        (date(2013, 5, 2), date(2013, 5, 1), date(2013, 5, 2)),
        (date(2026, 6, 5), date(2026, 6, 3), date(2026, 6, 5)),
        # On the holiday itself
        (date(2013, 5, 1), date(2013, 4, 29), date(2013, 4, 30)),
    ],
)
def test_loans_see_only_prices_published_by_the_valuation_date(
    valued_on: date, newest: date, newest_published: date
) -> None:
    found = book(valued_on - timedelta(days=60), valued_on + timedelta(days=30))
    closes = closing_prices(found, valued_on).prices.closes
    assert max(close.on for close in closes) == newest
    price = published(found, newest_published)
    assert price is not None and price.dates.price_date == newest
    [close] = [c for c in closes if c.on == newest and c.purity == 24]
    assert abs(close.per_gram - price.per_gram) < D("0.000001")
    assert min(close.on for close in closes) >= valued_on - timedelta(days=30)


def test_loan_maths_accepts_the_prices() -> None:
    valued_on = date(2026, 8, 3)
    # A rate that never divides evenly: loan.py refuses more than six decimals.
    found = build_book(
        raw(date(2026, 6, 1), valued_on, rupee=dict.fromkeys([valued_on], "0.037")), DUTY
    )
    loan = Loan(
        lender=Lender.NBFC,
        sanctioned_on=date(2026, 5, 1),
        valued_on=valued_on,
        repayment=Repayment.OTHER,
        purpose=Purpose.CONSUMPTION,
        outstanding=D(100000),
        gold=closing_prices(found, valued_on).prices,
        net_weight=D(10),
        purity=D(22),
    )
    result = assess(loan, FACTS)
    assert result.message is None and result.scenarios[0].gold_value is not None


# Anything at all

amounts = st.one_of(
    st.decimals(allow_nan=True, allow_infinity=True),
    st.decimals(min_value=D("0.01"), max_value=D(2000), places=4),
)
values = st.lists(
    st.builds(Value, st.dates(date(2011, 12, 1), date(2027, 2, 1)), amounts), max_size=30
)
near = st.lists(
    st.builds(Value, st.dates(date(2025, 10, 25), date(2025, 11, 25)), amounts), max_size=40
)


@settings(max_examples=150)
@given(
    data=st.dictionaries(st.sampled_from(list(Series)), st.one_of(values, near)),
    today=st.dates(date(2012, 1, 1), date(2027, 3, 1)),
)
def test_any_data_gives_a_result_and_never_looks_ahead(
    data: dict[Series, list[Value]], today: date
) -> None:
    found = build_book(data, DUTY, today=today)
    assert check_report(found) and latest_report(found, today)
    price_dates = [e.dates.price_date for e in found.estimates]
    assert len(set(price_dates)) == len(price_dates)
    for estimate in found.estimates:
        dates = estimate.dates
        assert dates.rate_date <= dates.price_date < dates.published_on <= today
        assert estimate.per_gram > 0
    known = {e.dates.price_date for e in found.estimates if e.dates.published_on <= today}
    assert {close.on for close in closing_prices(found, today).prices.closes} <= known


@settings(max_examples=100)
@given(seed=st.lists(st.integers(300, 900), min_size=15, max_size=15), cut=st.integers(3, 14))
def test_later_data_never_changes_what_was_known(seed: list[int], cut: int) -> None:
    days = working_days(date(2026, 8, 3), date(2026, 8, 21))
    data = raw(days[0], days[-1], gold={d: str(n) for d, n in zip(days, seed, strict=True)})
    on = days[cut]
    early = {series: [v for v in found if v.on <= on] for series, found in data.items()}
    assert closing_prices(build_book(data, DUTY), on) == closing_prices(build_book(early, DUTY), on)
