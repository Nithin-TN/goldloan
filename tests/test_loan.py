"""Loan maths against hand-worked cases, boundaries and every kind of loan."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from itertools import product
from typing import Any

import pytest
from loans import FACTS, NEW, VALUED, D, both, current, loan, older, run, said, single

from goldloan.facts import Confidence, Lender
from goldloan.loan import (
    MIN_CLOSES,
    Close,
    ClosingPrices,
    Farm,
    Purpose,
    Repayment,
    RuleSet,
    RupeeValues,
    TypedRate,
    assess,
)

BANK: dict[str, Any] = {"lender": Lender.COMMERCIAL_BANK, "farm": Farm.NO}
JANUARY = date(2026, 1, 1)
BULLET: dict[str, Any] = {"repayment": Repayment.BULLET}
INCOME: dict[str, Any] = {"purpose": Purpose.INCOME}


# Hand-worked cases. The figures were worked out on paper, not by this code.


def test_case_a() -> None:
    result = run(75000, single(65000))
    assert len(result.scenarios) == 1
    a = current(result)
    assert (a.limit_used, a.ltv, a.top_up) == (85, D("115.39"), 19750)
    assert a.extra_gold_value == D("23235.30")
    assert a.extra_gold_grams is None and said(a, "no rate per gram")
    assert a.over_limit and a.further_fall is None
    assert said(a, "alone. RBI uses the lower of the 30-day average")


def test_case_b() -> None:
    b = current(run(150000, single(160000)))
    assert (b.limit_used, b.top_up, b.extra_gold_value) == (85, 14000, D("16470.59"))


def test_case_c() -> None:
    result = run(85000, both(100000, 94000), sanctioned_on=JANUARY, **BANK)
    now, then = current(result), older(result)
    assert (now.gold_value, now.limit_used, now.top_up) == (94000, 85, 5100)
    assert (then.gold_value, then.limit_used, then.top_up) == (100000, 75, 10000)
    assert (now.extra_gold_value, then.extra_gold_value) == (6000, D("13333.34"))


def test_case_d() -> None:
    result = run(600000, both(800000, 750000), sanctioned_on=JANUARY, **BANK)
    now, then = current(result), older(result)
    assert (now.limit_used, now.top_up, now.smaller_top_up) == (75, 37500, None)
    assert (then.ltv, then.top_up, then.over_limit, then.further_fall) == (75, 0, False, 0)


def test_case_e() -> None:
    result = run(
        245000,
        both(310000, 310000),
        sanctioned_on=JANUARY,
        payable_at_maturity=D(260000),
        **BULLET,
    )
    now, then = current(result), older(result)
    assert (now.limit_used, now.ltv, now.top_up) == (80, D("83.88"), 12000)
    assert now.smaller_top_up == 10000
    assert said(now, "The minimum may be lower. Paying ₹10,000 ")
    assert said(now, "part-payment cuts the amount payable at maturity by exactly")
    assert (then.limit_used, then.top_up) == (75, 12500)


def test_case_f() -> None:
    f = current(run(250000, single(280000)))
    assert (f.limit_used, f.top_up) == (85, 12000)


def test_case_g() -> None:
    rate = TypedRate(D(11500), D(22))
    g = current(run(100000, rate, net_weight=D(10), purity=D(22)))
    assert (g.top_up, g.extra_gold_value, g.extra_gold_grams) == (2250, D("2647.06"), D("0.24"))


def test_case_h() -> None:
    result = run(85000, both(100000, 100000), sanctioned_on=date(2020, 10, 1), **BANK)
    now, then = current(result), older(result)
    assert (now.limit_used, now.top_up) == (85, 0)
    assert (then.limit_used, then.top_up) == (90, 0)
    assert said(then, "sanctioned up to 31 March 2021. RBI's circular does not say what happens")


def test_case_i() -> None:
    i = current(run(105000, both(115000, 115000), payable_at_maturity=D(100000), **BULLET))
    assert (i.limit_used, i.top_up) == (85, 7250)
    assert said(i, "may be overdue or carry extra charges")


# Boundaries


@pytest.mark.parametrize(
    ("amount", "limit"),
    [
        ("249999.99", 85),
        ("250000", 85),
        ("250000.01", 80),
        ("499999.99", 80),
        ("500000", 80),
        ("500000.01", 75),
    ],
)
def test_tier_edges(amount: str, limit: int) -> None:
    gold = single(1000000)
    assert current(run(amount, gold)).limit_used == limit
    assert current(run(1000, gold, borrower_total=D(amount))).limit_used == limit
    bullet = run(1000, gold, payable_at_maturity=D(amount), **BULLET)
    assert current(bullet).limit_used == limit


def test_sanction_date_decides_the_number_of_scenarios() -> None:
    def rules(day: date) -> list[RuleSet]:
        return [s.rules for s in run(1000, single(2000), sanctioned_on=day).scenarios]

    assert rules(date(2026, 3, 31)) == [RuleSet.CURRENT, RuleSet.OLDER]
    assert rules(date(2026, 4, 1)) == [RuleSet.CURRENT]


def test_current_rules_are_not_applied_before_they_start() -> None:
    before = run(800, single(1000), sanctioned_on=JANUARY, valued_on=date(2026, 3, 31))
    assert "not yet in force on this date" in (current(before).message or "")
    assert current(before).top_up is None
    assert older(before).top_up == 50
    after = run(900, single(1000), sanctioned_on=JANUARY, valued_on=date(2026, 4, 1))
    assert (current(after).message, current(after).top_up) == (None, 50)


@pytest.mark.parametrize(
    ("day", "limit"),
    [
        (date(2020, 8, 5), 75),
        (date(2020, 8, 6), 90),
        (date(2021, 3, 31), 90),
        (date(2021, 4, 1), 75),
    ],
)
def test_older_bank_limit_follows_the_sanction_date(day: date, limit: int) -> None:
    for farm in (Farm.NO, Farm.UNKNOWN):
        changes = BANK | {"farm": farm}
        found = older(run(1000, single(1000), sanctioned_on=day, **changes))
        assert (found.limit_used, found.top_up) == (limit, 1000 - 10 * limit)
        assert said(found, "does not say what happens to those") == (limit == 90)
    assert older(run(1000, single(1000), sanctioned_on=day)).limit_used == 75  # an NBFC


# Every mix of lender, purpose and farm answer


@pytest.mark.parametrize(("lender", "purpose", "farm"), list(product(Lender, Purpose, Farm)))
def test_every_kind_of_loan(lender: Lender, purpose: Purpose, farm: Farm) -> None:
    result = run(
        900, single(1000), lender=lender, purpose=purpose, farm=farm, sanctioned_on=JANUARY
    )
    if purpose is Purpose.CONSUMPTION and farm is Farm.YES:
        assert "cannot also be a consumption loan" in (result.message or "")
        assert result.scenarios == ()
        return

    now, then = current(result), older(result)
    assert (now.gold_value, now.ltv) == (1000, 90)
    if purpose is Purpose.INCOME:
        assert now.top_up is None and now.rbi_limit is None
        assert "Enter the limit in your loan agreement" in (now.message or "")
        assert "no-ltv-limit-for-income-generating" in {f.id for f in now.facts}
    else:
        assert now.top_up == 50

    ids = {f.id: f.confidence for f in then.facts}
    if lender not in (Lender.COMMERCIAL_BANK, Lender.NBFC):
        assert "Not in our sources" in (then.message or "") and then.top_up is None
    elif farm is Farm.YES and lender is Lender.COMMERCIAL_BANK:
        assert then.message and then.top_up is None and then.limit_used is None
        assert (then.gold_value, then.ltv) == (1000, 90)
        assert ids["older-bank-farm-loans"] is Confidence.REPORTED
    else:
        assert then.top_up == 150
        nbfc = lender is Lender.NBFC
        assert ("older-nbfc-ltv-practice" in ids) == nbfc
        assert ("older-ltv-maintained" in ids) == (not nbfc)
        assert said(then, "Assumes LTV is measured on the outstanding amount") == nbfc
        assert said(then, "Assumes the limit applies through the whole loan") == nbfc
        assert said(then, "circular does not mention farm loans") == (farm is Farm.YES)
        unsure = farm is Farm.UNKNOWN and purpose is Purpose.INCOME
        assert said(then, "You did not say whether this is a farm loan") == unsure


# Limits


def test_agreement_limit() -> None:
    lower = current(run(900, single(1000), agreement_limit=D(70)))
    assert (lower.rbi_limit, lower.agreement_limit, lower.limit_used) == (85, 70, 70)
    assert lower.top_up == 200 and said(lower, "lower than RBI's 85%")
    higher = current(run(900, single(1000), agreement_limit=D(95)))
    assert (higher.limit_used, higher.top_up) == (85, 50)
    assert said(higher, "a lender may not go above RBI's")
    income = current(run(900, single(1000), agreement_limit=D(88), **INCOME))
    assert (income.rbi_limit, income.limit_used, income.top_up) == (None, 88, 20)


def test_borrower_total() -> None:
    alone = current(run(200000, single(220000)))
    assert alone.limit_used == 85 and said(alone, "total was not given")
    known = current(run(200000, single(220000), borrower_total=D(600000)))
    assert (known.limit_used, known.top_up) == (75, 35000)
    assert not said(known, "total was not given")


def test_total_of_an_overdue_bullet_loan_counts_the_larger_amount() -> None:
    changes: dict[str, Any] = {"payable_at_maturity": D(100000), "borrower_total": D(245001)}
    # 2,45,001 counts this loan at 1,00,000. At 1,05,000 the total is just over 2.5 lakh.
    assert current(run(105000, single(200000), **changes, **BULLET)).limit_used == 80


def test_sanctioned_amount_is_noted_only_when_it_changes_the_limit() -> None:
    gold = single(280000)
    unknown = current(run(245000, gold))
    assert said(unknown, "If your lender uses the sanctioned amount, the limit may differ")
    other = current(run(245000, gold, sanctioned_amount=D(260000)))
    assert (other.limit_used, other.top_up) == (85, 7000)
    assert said(other, "the limit is 80% and the top-up is ₹21,000.")
    same = current(run(245000, gold, sanctioned_amount=D(249000)))
    assert not said(same, "sanctioned amount")


def test_top_up_is_held_at_the_amount_outstanding() -> None:
    changes: dict[str, Any] = {"payable_at_maturity": D(150000), **BULLET}
    capped = current(run("100000.50", single(10000), **changes))
    assert capped.top_up == 100001
    assert said(capped, "plus any closing charges")


def test_missing_maturity_amount_still_gives_the_older_result() -> None:
    result = run(800, single(1000), sanctioned_on=JANUARY, **BULLET)
    assert "Enter the amount payable at maturity" in (current(result).message or "")
    assert current(result).gold_value == 1000
    assert older(result).top_up == 50


# Valuation


def prices(
    days: int = 21, rate: int = 10000, purity: int = 22, until: date = VALUED
) -> tuple[Close, ...]:
    return tuple(Close(until - timedelta(days=n), D(purity), D(rate)) for n in range(1, days + 1))


WEIGHED: dict[str, Any] = {"net_weight": D(10), "purity": D(22), "sanctioned_on": JANUARY}


def test_closing_prices() -> None:
    closes = (Close(VALUED - timedelta(days=1), D(22), D(8000)), *prices()[1:])
    result = run(75000, ClosingPrices(closes), **WEIGHED)
    now, then = current(result), older(result)
    assert (now.gold_value, now.value_basis) == (80000, "the previous close, of 22 December 2026")
    assert (now.top_up, now.extra_gold_grams) == (7000, D("1.03"))  # 8,235.30 at 8,000 a gram
    assert (then.gold_value, then.value_basis) == (D("99047.61"), "the 30-day average")
    assert (then.top_up, then.over_limit) == (715, True)


def test_window_is_the_thirty_days_before_valuation() -> None:
    odd = [
        Close(VALUED, D(22), D(1)),
        Close(VALUED + timedelta(days=1), D(22), D(1)),
        Close(VALUED - timedelta(days=31), D(22), D(1)),
    ]
    inside = Close(VALUED - timedelta(days=30), D(22), D(10000))
    then = older(run(1000, ClosingPrices((*odd, inside, *prices())), **WEIGHED))
    assert then.gold_value == 100000 and said(then, "uses the 22 closing prices")
    none = run(1000, ClosingPrices(tuple(odd)), **WEIGHED)
    for scenario in none.scenarios:
        assert "no closing price in the 30 days" in (scenario.message or "")


def test_too_few_closes_are_not_called_a_30_day_average() -> None:
    few = older(run(1000, ClosingPrices(prices(MIN_CLOSES - 1)), **WEIGHED))
    assert few.value_basis == "the average of the 14 closing prices given"
    assert said(few, "not a true 30-day average")
    enough = older(run(1000, ClosingPrices(prices(MIN_CLOSES)), **WEIGHED))
    assert enough.value_basis == "the 30-day average"


def test_old_price_is_flagged_after_five_days() -> None:
    def flagged(gap: int) -> bool:
        closes = prices(until=VALUED - timedelta(days=gap - 1))
        return said(current(run(1000, ClosingPrices(closes), **WEIGHED)), "The price is old")

    assert not flagged(5)
    assert flagged(6)


def test_one_purity_is_used_throughout() -> None:
    # 22 carat is missing on one day, so 24 carat, which is there every day, is used.
    closes = (*prices(purity=24, rate=12000), *prices(purity=22, rate=10000)[1:])
    now = current(run(1000, ClosingPrices(closes), **WEIGHED))
    assert now.gold_value == 110000 and said(now, "24 carat price is used")
    assert "gold-purity-adjustment" in {f.id for f in now.facts}


def test_purity_changes_by_day_only_if_none_covers_them_all() -> None:
    closes = (*prices(purity=24, rate=12000)[:10], *prices(purity=22, rate=10000)[10:20])
    result = run(1000, ClosingPrices(closes), **WEIGHED)
    assert older(result).gold_value == 105000
    assert said(older(result), "each day uses the nearest purity")


def test_purity_tie_takes_the_lower_value() -> None:
    closes = (*prices(purity=20, rate=10000), *prices(purity=24, rate=11000))
    result = run(1000, ClosingPrices(closes), **WEIGHED)
    assert [s.gold_value for s in result.scenarios] == [D("100833.33")] * 2


def test_lower_and_higher_purity_in_the_older_scenario() -> None:
    changes = WEIGHED | {"purity": D(18)}
    lower = older(run(1000, ClosingPrices(prices()), **changes))
    assert lower.gold_value == D("81818.18")
    changes["purity"] = D(24)
    higher = older(run(1000, ClosingPrices(prices()), **changes))
    assert higher.gold_value == D("109090.90") and said(higher, "covers only lower purity")


def test_repeating_decimals_do_not_round_a_rupee_up() -> None:
    # 10 g of 21 carat at 11,000 for 22 carat is exactly 1,05,000, and 85% is 89,250.
    rate = TypedRate(D(11000), D(22))
    now = current(run(89251, rate, net_weight=D(10), purity=D(21)))
    assert now.top_up == 1


def test_further_fall() -> None:
    result = run(68000, both(120000, 100000), sanctioned_on=JANUARY)
    now, then = current(result), older(result)
    assert (now.further_fall, now.over_limit) == (20, False)
    assert now.fall_measured_from == "the previous close value given"
    assert said(now, "average can also cause a breach later")
    assert then.further_fall == D("24.44")  # 68,000 / 0.75 is 90,666.67
    assert said(then, "in the average, not in today's price")
    # The average is the lower one, but a breach still needs the close to fall to 80,000.
    assert current(run(68000, both(90000, 100000))).further_fall == 20


def test_only_one_of_the_two_values() -> None:
    average = current(run(800, RupeeValues(average=D(1000))))
    assert average.gold_value == 1000 and said(average, "previous close value was not given")
    close = run(800, RupeeValues(previous_close=D(1000)), sanctioned_on=JANUARY)
    assert said(current(close), "average value was not given")
    assert older(close).top_up == 50 and said(older(close), "which was not given")


# Bad input


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"outstanding": D(0)}, "more than zero"),
        ({"outstanding": D("NaN")}, "not a number"),
        ({"outstanding": D("Infinity")}, "not a number"),
        ({"outstanding": 1000.0}, "not a number"),
        ({"outstanding": D("1e13")}, "or less"),
        ({"outstanding": D("1.0000001")}, "six decimal places"),
        ({"lender": "nbfc"}, "lender type"),
        ({"farm": None}, "farm loan answer"),
        ({"valued_on": datetime(2026, 12, 23)}, "must both be dates"),
        ({"valued_on": date(2026, 5, 31)}, "after the valuation date"),
        ({"agreement_limit": D(101)}, "100 or less"),
        ({"borrower_total": D(999)}, "less than this loan alone"),
        ({"gold": None}, "closing prices, one rate, or rupee values"),
        ({"gold": RupeeValues()}, "at least one gold value"),
        ({"gold": RupeeValues(D(1), D(1), D(1))}, "either one single"),
        ({"gold": TypedRate(D(1), D(22))}, "net weight and purity"),
        ({"gold": TypedRate(D(1), D(25))}, "24 or less"),
        ({"gold": ClosingPrices(prices() * 2)}, "two closing prices for 22 carat"),
        ({"gold": ClosingPrices((None,))}, "needs a date"),  # type: ignore[arg-type]
    ],
)
def test_bad_input_gets_a_plain_message(changes: dict[str, Any], message: str) -> None:
    result = assess(replace(loan(1000, single(2000)), **changes), FACTS)
    assert message in (result.message or "")
    assert result.scenarios == ()


def test_an_income_loan_is_not_part_of_the_consumption_total() -> None:
    assert run(1000, single(2000), borrower_total=D(500), **INCOME).message is None


def test_no_facts_gives_messages_not_errors() -> None:
    result = assess(loan(1000, single(2000)), [])
    assert [s.top_up for s in result.scenarios] == [None, None]
    assert all("Not in our sources" in (s.message or "") for s in result.scenarios)


def test_a_fact_in_the_wrong_form_gives_a_message() -> None:
    facts = [f.model_copy(update={"value": "?"}) if f.id == "ltv-limits" else f for f in FACTS]
    (result,) = assess(loan(1000, single(2000), sanctioned_on=NEW), facts).scenarios
    assert "not in a form this tool can use" in (result.message or "")


def test_facts_used_carry_their_confidence() -> None:
    used = {f.id: f.confidence for f in current(run(1000, single(2000))).facts}
    assert used["ltv-limits"] is Confidence.VERIFIED
    assert used["gold-valuation-method"] is Confidence.VERIFIED
