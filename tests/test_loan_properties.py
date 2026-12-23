"""Things that must hold for any loan."""

from dataclasses import fields, replace
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any

from hypothesis import given
from hypothesis import strategies as st
from loans import FACTS, VALUED, D

from goldloan.facts import Lender
from goldloan.loan import (
    Close,
    ClosingPrices,
    Farm,
    Loan,
    Purpose,
    Repayment,
    Result,
    RupeeValues,
    TypedRate,
    assess,
)

START = date(2026, 4, 1)
money = st.decimals(1, 10**6, places=2) | st.decimals(200000, 600000, places=2)
rates = st.decimals(1000, 20000, places=2)
carats = st.sampled_from([D(18), D(20), D(21), D(22), D("23.5"), D(24)])


@st.composite
def closing_prices(draw: st.DrawFn, before: date) -> ClosingPrices:
    keys = draw(
        st.lists(st.tuples(st.integers(0, 40), carats), min_size=1, max_size=40, unique=True)
    )
    return ClosingPrices(
        tuple(Close(before - timedelta(days=n), purity, draw(rates)) for n, purity in keys)
    )


def near_to(amount: Decimal) -> Decimal:
    return max(D("0.01"), amount.quantize(D("0.01")))


@st.composite
def loans(draw: st.DrawFn) -> Loan:
    """A loan that passes the input checks.

    Mostly valued under the current rules, near its limit, so the maths is reached.
    """
    early = draw(st.integers(0, 5)) == 0
    valued_on = draw(st.dates(date(2021, 1, 1), VALUED) if early else st.dates(START, VALUED))
    sanctioned_on = draw(st.dates(date(2013, 1, 1), valued_on))
    purpose, farm = draw(
        st.sampled_from(
            [(p, f) for p in Purpose for f in Farm if (p, f) != (Purpose.CONSUMPTION, Farm.YES)]
        )
    )
    outstanding = draw(money)
    near = st.decimals(D("0.8"), 2, places=2).map(lambda ratio: near_to(outstanding * ratio))
    maturity = draw(st.none() | near | near | money)
    gold = draw(
        closing_prices(valued_on)
        | st.builds(TypedRate, rates, carats)
        | st.builds(RupeeValues, average=near, previous_close=st.none() | near)
        | st.builds(RupeeValues, single=near | money)
    )
    return Loan(
        lender=draw(st.sampled_from([Lender.COMMERCIAL_BANK, Lender.NBFC, *Lender])),
        sanctioned_on=sanctioned_on,
        valued_on=valued_on,
        repayment=draw(st.sampled_from(Repayment)),
        purpose=purpose,
        outstanding=outstanding,
        gold=gold,
        net_weight=draw(st.decimals(D("0.1"), 1000, places=3)),
        purity=draw(carats),
        payable_at_maturity=maturity,
        sanctioned_amount=draw(st.none() | near),
        borrower_total=draw(
            st.none() | money.map(lambda more: more + max(outstanding, maturity or outstanding))
        ),
        farm=farm,
        agreement_limit=draw(st.none() | st.decimals(1, 100, places=1)),
    )


def basis_of(loan: Loan, current: bool) -> Decimal:
    if current and loan.repayment is Repayment.BULLET and loan.payable_at_maturity:
        return max(loan.outstanding, loan.payable_at_maturity)
    return loan.outstanding


def cheaper(loan: Loan, factor: Decimal) -> Loan:
    def cut(amount: Decimal | None) -> Any:
        return amount and max(D("0.01"), (amount * factor).quantize(D("0.01")))

    match loan.gold:
        case ClosingPrices(closes):
            gold = ClosingPrices(tuple(replace(c, per_gram=cut(c.per_gram)) for c in closes))
        case TypedRate(per_gram, purity):
            gold = TypedRate(cut(per_gram), purity)
        case RupeeValues(average, previous_close, single):
            gold = RupeeValues(cut(average), cut(previous_close), cut(single))
    return replace(loan, gold=gold)


@given(loans(), st.decimals(D("0.01"), 1, places=2))
def test_a_lower_gold_price_never_reduces_the_top_up(loan: Loan, factor: Decimal) -> None:
    before, after = assess(loan, FACTS), assess(cheaper(loan, factor), FACTS)
    for high, low in zip(before.scenarios, after.scenarios, strict=True):
        assert (high.top_up is None) == (low.top_up is None)
        if high.top_up is not None and low.top_up is not None:
            assert low.top_up >= high.top_up


@given(loans(), st.data())
def test_one_lower_closing_price_never_reduces_the_top_up(loan: Loan, data: st.DataObject) -> None:
    gold = data.draw(closing_prices(loan.valued_on))
    which = data.draw(st.integers(0, len(gold.closes) - 1))
    lower = replace(gold.closes[which], per_gram=D(1))
    dipped = ClosingPrices((*gold.closes[:which], lower, *gold.closes[which + 1 :]))
    before = assess(replace(loan, gold=gold), FACTS)
    after = assess(replace(loan, gold=dipped), FACTS)
    for high, low in zip(before.scenarios, after.scenarios, strict=True):
        if high.top_up is not None and low.top_up is not None:
            assert low.top_up >= high.top_up


@given(loans())
def test_paying_brings_the_loan_within_its_limit(loan: Loan) -> None:
    for index, scenario in enumerate(assess(loan, FACTS).scenarios):
        if scenario.top_up is None:
            continue
        assert scenario.gold_value is not None and scenario.limit_used is not None
        assert scenario.top_up >= 0
        basis = basis_of(loan, current=index == 0)
        if scenario.top_up < loan.outstanding:  # otherwise nothing is left to owe
            left = Fraction(basis) - Fraction(scenario.top_up)
            # gold_value is rounded down by under a paisa, so allow for that much.
            allowed = Fraction(scenario.limit_used) / 100 * (Fraction(scenario.gold_value))
            assert left <= allowed + Fraction(1, 100)
            assert scenario.over_limit == (scenario.top_up > 0)


@given(loans())
def test_adding_gold_brings_the_loan_within_its_limit(loan: Loan) -> None:
    for index, scenario in enumerate(assess(loan, FACTS).scenarios):
        if scenario.extra_gold_value is None:
            continue
        assert scenario.gold_value is not None and scenario.limit_used is not None
        basis = Fraction(basis_of(loan, current=index == 0))
        needed = basis * 100 / Fraction(scenario.limit_used)
        value = Fraction(scenario.gold_value) + Fraction(1, 100)
        assert value + Fraction(scenario.extra_gold_value) >= needed
        if scenario.extra_gold_grams is not None and loan.net_weight:
            per_gram = value / Fraction(loan.net_weight)
            assert value + Fraction(scenario.extra_gold_grams) * per_gram >= needed


@given(loans())
def test_the_smaller_payment_is_enough_under_the_higher_limit(loan: Loan) -> None:
    result = assess(loan, FACTS)
    first = result.scenarios[0]
    if first.smaller_top_up is None:
        return
    paid = first.smaller_top_up
    assert first.top_up is not None and 0 < paid < first.top_up
    if loan.outstanding <= paid:
        return
    basis = basis_of(loan, current=True)
    bullet = loan.repayment is Repayment.BULLET and loan.payable_at_maturity
    counted = loan.payable_at_maturity if bullet and loan.payable_at_maturity else loan.outstanding
    total = loan.borrower_total
    after = replace(
        loan,
        outstanding=loan.outstanding - paid,
        payable_at_maturity=basis - paid if bullet else loan.payable_at_maturity,
        borrower_total=total - counted + basis - paid if total else None,
    )
    assert assess(after, FACTS).scenarios[0].top_up == 0


@given(loans())
def test_valid_loans_get_every_scenario(loan: Loan) -> None:
    result = assess(loan, FACTS)
    assert result.message is None
    assert len(result.scenarios) == (2 if loan.sanctioned_on < START else 1)
    check_figures(result)


ANYTHING: st.SearchStrategy[Any] = (
    st.none()
    | st.decimals()
    | st.floats()
    | st.integers()
    | st.text(max_size=5)
    | st.dates()
    | st.datetimes()
    | st.sampled_from([*Lender, *Purpose, *Farm, *Repayment])
    | st.builds(RupeeValues, st.decimals(), st.decimals(), st.none() | st.decimals())
    | st.builds(TypedRate, st.decimals(), st.decimals())
    | st.builds(
        ClosingPrices,
        st.lists(st.builds(Close, st.dates(), st.decimals(), st.decimals())).map(tuple),
    )
)
NAMES = [f.name for f in fields(Loan)]


@given(loans(), st.dictionaries(st.sampled_from(NAMES), ANYTHING, max_size=4))
def test_no_input_raises_or_gives_nan(loan: Loan, junk: dict[str, Any]) -> None:
    check_figures(assess(replace(loan, **junk), FACTS))


@given(st.fixed_dictionaries({name: ANYTHING for name in NAMES}))
def test_no_nonsense_raises(junk: dict[str, Any]) -> None:
    check_figures(assess(Loan(**junk), FACTS))


tiny_to_huge = st.decimals(D("0.000001"), 10**12, places=6)


@given(loans(), tiny_to_huge, tiny_to_huge, tiny_to_huge, tiny_to_huge)
def test_extreme_sizes(
    loan: Loan, owed: Decimal, weight: Decimal, rate: Decimal, maturity: Decimal
) -> None:
    extreme = replace(
        loan,
        outstanding=owed,
        net_weight=weight,
        gold=TypedRate(rate, D(22)),
        payable_at_maturity=maturity,
        borrower_total=None,
    )
    result = assess(extreme, FACTS)
    assert result.message is None
    check_figures(result)


def check_figures(result: Result) -> None:
    assert (result.message is None) == bool(result.scenarios)
    for scenario in result.scenarios:
        assert scenario.message or scenario.top_up is not None
        for item in fields(scenario):
            value = getattr(scenario, item.name)
            if isinstance(value, Decimal):
                assert value.is_finite() and value >= 0
