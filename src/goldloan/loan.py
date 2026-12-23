"""Loan maths: LTV, and the top-up that brings a gold loan back to its limit.

Pure functions. The caller loads the facts and passes them in with the loan. Limits and
methods come from the facts; the constants below are our own choices, not RBI's.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal, localcontext
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, TypeAdapter, ValidationError

from goldloan.facts import Confidence, Fact, Lender

MIN_CLOSES = 15  # fewer than this is not called a 30-day average; a usual window has 20 to 22
OLD_PRICE_DAYS = 5  # a latest close older than this is flagged

_LARGEST = Decimal(10) ** 12
_SMALLEST = Decimal("0.000001")
_PURE = Decimal(24)
_HUNDRED = Decimal(100)
_RUPEE = Decimal(1)
_CENT = Decimal("0.01")  # a paisa, 0.01 g or 0.01 per cent
# Repeating decimals leave dust far below any real amount. It must not round a rupee up.
_DUST = Decimal("1e-40")
_PRECISION = Context(prec=110)


class Repayment(StrEnum):
    BULLET = "bullet"
    OTHER = "other"


class Purpose(StrEnum):
    CONSUMPTION = "consumption"
    INCOME = "income-generating"


class Farm(StrEnum):
    YES = "yes"
    NO = "no"
    UNKNOWN = "unknown"


class RuleSet(StrEnum):
    CURRENT = "current rules"
    OLDER = "if your lender still applies the older limit"


@dataclass(frozen=True)
class Close:
    on: date
    purity: Decimal  # carats
    per_gram: Decimal


@dataclass(frozen=True)
class ClosingPrices:
    closes: tuple[Close, ...]


@dataclass(frozen=True)
class TypedRate:
    per_gram: Decimal
    purity: Decimal  # carats


@dataclass(frozen=True)
class RupeeValues:
    """What the pledged gold is worth. Give single, or one or both of the others."""

    average: Decimal | None = None
    previous_close: Decimal | None = None
    single: Decimal | None = None


@dataclass(frozen=True)
class Loan:
    lender: Lender
    sanctioned_on: date
    valued_on: date
    repayment: Repayment
    purpose: Purpose
    outstanding: Decimal  # including accrued interest
    gold: ClosingPrices | TypedRate | RupeeValues
    net_weight: Decimal | None = None  # grams; not needed with rupee values
    purity: Decimal | None = None  # carats; not needed with rupee values
    payable_at_maturity: Decimal | None = None  # bullet loans
    sanctioned_amount: Decimal | None = None
    borrower_total: Decimal | None = None  # consumption loans with this lender, this one included
    farm: Farm = Farm.UNKNOWN
    agreement_limit: Decimal | None = None  # per cent


@dataclass(frozen=True)
class FactUsed:
    id: str
    confidence: Confidence


@dataclass(frozen=True)
class Scenario:
    """The result under one set of rules. A None could not be worked out; message says why."""

    rules: RuleSet
    message: str | None = None
    gold_value: Decimal | None = None
    value_basis: str | None = None
    ltv: Decimal | None = None  # per cent
    rbi_limit: Decimal | None = None
    agreement_limit: Decimal | None = None
    limit_used: Decimal | None = None
    lowest_value: Decimal | None = None  # below this gold value the loan is over; not rounded
    top_up: Decimal | None = None
    smaller_top_up: Decimal | None = None  # enough if the lender then applies the higher limit
    extra_gold_value: Decimal | None = None
    extra_gold_grams: Decimal | None = None
    over_limit: bool | None = None
    further_fall: Decimal | None = None  # per cent; None when already over the limit
    fall_measured_from: str | None = None
    facts: tuple[FactUsed, ...] = ()
    assumptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Result:
    """Either a message about the input, or one or two scenarios."""

    message: str | None
    scenarios: tuple[Scenario, ...]


class _Tier(BaseModel):
    above_inr: Decimal
    up_to_inr: Decimal | None
    max_ltv: Decimal


class _CurrentMethod(BaseModel):
    method: Literal["lower_of"]
    inputs: tuple[Literal["average_close"], Literal["preceding_day_close"]]
    average_days: int


class _OlderMethod(BaseModel):
    method: Literal["average_close"]
    average_days: int
    carat: Decimal


class _Stop(Exception):
    """Ends a scenario early. The message is shown to the user."""


def assess(loan: Loan, facts: Iterable[Fact]) -> Result:
    """The top-up under the current rules and, for a loan from before them, the older ones."""
    with localcontext(_PRECISION):
        if problem := _problem(loan):
            return Result(problem, ())
        rules = _Rules(facts, loan.lender)
        scenarios = [_scenario(loan, rules, RuleSet.CURRENT)]
        start = rules.first_day("ltv-limits")
        if start is None or loan.sanctioned_on < start:
            scenarios.append(_scenario(loan, rules, RuleSet.OLDER))
        return Result(None, tuple(scenarios))


# Checking the input


def _problem(loan: Loan) -> str | None:
    """What is wrong with the input, if anything. Trusts no type, so nothing later fails."""
    kinds: list[tuple[str, object, type]] = [
        ("lender type", loan.lender, Lender),
        ("repayment type", loan.repayment, Repayment),
        ("purpose", loan.purpose, Purpose),
        ("farm loan answer", loan.farm, Farm),
    ]
    for name, value, kind in kinds:
        if not isinstance(value, kind):
            return f"The {name} is not one of the choices."
    if not (_is_day(loan.sanctioned_on) and _is_day(loan.valued_on)):
        return "The sanction date and the valuation date must both be dates."
    if loan.sanctioned_on > loan.valued_on:
        return "The sanction date is after the valuation date."

    if bad := _bad_number("amount outstanding", loan.outstanding):
        return bad
    optional: list[tuple[str, object, Decimal]] = [
        ("net gold weight", loan.net_weight, _LARGEST),
        ("purity in carats", loan.purity, _PURE),
        ("amount payable at maturity", loan.payable_at_maturity, _LARGEST),
        ("sanctioned amount", loan.sanctioned_amount, _LARGEST),
        ("borrower's total", loan.borrower_total, _LARGEST),
        ("limit in the loan agreement", loan.agreement_limit, _HUNDRED),
    ]
    for name, value, largest in optional:
        if value is not None and (bad := _bad_number(name, value, largest)):
            return bad
    if bad := _bad_gold(loan, loan.gold):
        return bad

    if loan.purpose is Purpose.CONSUMPTION and loan.farm is Farm.YES:
        return (
            "A farm loan counts as income-generating, so it cannot also be a consumption loan."
            " Change one of the two answers."
        )
    if loan.borrower_total is None or loan.purpose is Purpose.INCOME:
        return None  # an income-generating loan is not part of the consumption total
    this_loan = loan.outstanding
    if loan.repayment is Repayment.BULLET and loan.payable_at_maturity is not None:
        this_loan = loan.payable_at_maturity
    if loan.borrower_total < this_loan:
        return "The borrower's total is less than this loan alone. It should include this loan."
    return None


def _is_day(value: object) -> bool:
    return type(value) is date  # a datetime is also a date, but cannot be compared with one


def _bad_number(name: str, value: object, largest: Decimal = _LARGEST) -> str | None:
    if not isinstance(value, Decimal) or not value.is_finite():
        return f"The {name} is not a number."
    if value <= 0:
        return f"The {name} must be more than zero."
    if value > largest:
        return f"The {name} must be {largest:,f} or less."
    if value != value.quantize(_SMALLEST):
        return f"The {name} has more than six decimal places."
    return None


def _bad_gold(loan: Loan, gold: object) -> str | None:
    if isinstance(gold, RupeeValues):
        given: list[tuple[str, object]] = [
            ("30-day average value", gold.average),
            ("previous close value", gold.previous_close),
            ("gold value", gold.single),
        ]
        given = [(name, value) for name, value in given if value is not None]
        if not given:
            return "Give at least one gold value."
        if gold.single is not None and len(given) > 1:
            return "Give either one single gold value, or the average and previous close values."
        return next((bad for name, value in given if (bad := _bad_number(name, value))), None)

    if isinstance(gold, TypedRate):
        bad = _bad_number("rate per gram", gold.per_gram)
        bad = bad or _bad_number("purity of the rate", gold.purity, _PURE)
    elif isinstance(gold, ClosingPrices):
        bad = _bad_closes(gold.closes)
    else:
        return "Give the gold value as closing prices, one rate, or rupee values."
    if bad:
        return bad
    if loan.net_weight is None or loan.purity is None:
        return "The net weight and purity are needed to value the gold from a price."
    return None


def _bad_closes(closes: object) -> str | None:
    if not isinstance(closes, tuple):
        return "The closing prices are not a list of prices."
    seen: set[tuple[date, Decimal]] = set()
    for close in closes:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(close, Close) or not _is_day(close.on):
            return "Each closing price needs a date, a purity and a rate per gram."
        bad = _bad_number("closing price", close.per_gram)
        bad = bad or _bad_number("purity of a closing price", close.purity, _PURE)
        if bad:
            return bad
        if (close.on, close.purity) in seen:
            return f"There are two closing prices for {close.purity} carat on {_day(close.on)}."
        seen.add((close.on, close.purity))
    return None


# Looking up facts


class _Rules:
    """The facts for one type of lender."""

    def __init__(self, facts: Iterable[Fact], lender: Lender) -> None:
        self._versions: dict[str, list[Fact]] = {}
        for fact in facts:
            if fact.lender is lender:
                self._versions.setdefault(fact.id, []).append(fact)

    def on(self, fact_id: str, day: date) -> Fact | None:
        versions = self._versions.get(fact_id, [])
        return next((f for f in versions if f.starts <= day <= f.ends), None)

    def first_day(self, fact_id: str) -> date | None:
        return min((f.starts for f in self._versions.get(fact_id, [])), default=None)

    def next_after(self, fact: Fact) -> Fact | None:
        later = [f for f in self._versions[fact.id] if f.starts > fact.ends]
        return min(later, key=lambda f: f.starts, default=None)


@dataclass
class _Draft:
    """A scenario being worked out: the facts it used and what it assumed."""

    loan: Loan
    rules: _Rules
    day: date  # the date that picks the version of each fact
    used: dict[str, Fact] = field(default_factory=dict[str, Fact])
    notes: list[str] = field(default_factory=list[str])

    def find(self, fact_id: str) -> Fact | None:
        fact = self.rules.on(fact_id, self.day)
        if fact:
            self.used[fact_id] = fact
        return fact

    def need(self, fact_id: str) -> Fact:
        if fact := self.find(fact_id):
            return fact
        raise _Stop(
            f"Not in our sources: we have no rule ({fact_id}) for this type of lender"
            f" on {_day(self.day)}."
        )

    def need_value[T](self, fact_id: str, shape: type[T]) -> T:
        value: Any = self.need(fact_id).value
        try:
            return TypeAdapter(shape).validate_python(value)
        except ValidationError:
            raise _Stop(f"Our rule {fact_id} is not in a form this tool can use.") from None

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)


# Valuing the gold


@dataclass(frozen=True)
class _Worth:
    """The pledged gold in rupees, by each measure we have."""

    average: Decimal | None = None
    average_name: str = ""
    close: Decimal | None = None
    close_name: str = ""
    single: Decimal | None = None
    single_name: str = ""


@dataclass(frozen=True)
class _Value:
    amount: Decimal
    basis: str
    close: Decimal | None  # set only where the previous close is itself a test
    close_name: str
    is_average: bool
    has_average: bool


def _worth(draft: _Draft, days: int, target: Decimal | None, lower_of: bool) -> _Worth:
    """Each measure of the gold's value. target is the purity to price at, if known."""
    loan, gold = draft.loan, draft.loan.gold
    if isinstance(gold, RupeeValues):
        return _Worth(
            gold.average, f"the {days}-day average value given",
            gold.previous_close, "the previous close value given",
            gold.single, "the single value given",
        )  # fmt: skip
    if loan.net_weight is None or loan.purity is None or target is None:
        raise _Stop("The net weight and purity are needed to value the gold from a price.")
    fine = loan.net_weight * loan.purity
    if isinstance(gold, TypedRate):
        if gold.purity != target:
            draft.find("gold-purity-adjustment")
            draft.note(
                f"The rate given is for {_plain(gold.purity)} carat gold, so it is adjusted in"
                f" proportion to {_plain(target)} carat."
            )
        return _Worth(single=fine * gold.per_gram / gold.purity, single_name="the rate given")
    return _worth_from_closes(draft, gold.closes, days, target, fine, lower_of)


def _worth_from_closes(
    draft: _Draft,
    closes: tuple[Close, ...],
    days: int,
    target: Decimal,
    fine: Decimal,
    lower_of: bool,
) -> _Worth:
    valued_on = draft.loan.valued_on
    by_day: dict[date, dict[Decimal, Decimal]] = {}
    for close in closes:
        if 1 <= (valued_on - close.on).days <= days:
            by_day.setdefault(close.on, {})[close.purity] = close.per_gram
    if not by_day:
        raise _Stop(f"There is no closing price in the {days} days before {_day(valued_on)}.")
    latest, count = max(by_day), len(by_day)

    def measure(purity: Decimal) -> tuple[Decimal, Decimal]:
        total = sum((prices[purity] for prices in by_day.values()), Decimal(0))
        return fine * total / (purity * count), fine * by_day[latest][purity] / purity

    on_every_day = set[Decimal].intersection(*(set(prices) for prices in by_day.values()))
    if on_every_day:
        # On a tie, the purity that gives the lower value.
        purity = min(
            _nearest(on_every_day, target),
            key=lambda p: min(measure(p)) if lower_of else measure(p)[0],
        )
        average, close = measure(purity)
        if purity != target:
            draft.find("gold-purity-adjustment")
            draft.note(
                f"There is no {_plain(target)} carat price for every day, so the"
                f" {_plain(purity)} carat price is used and adjusted in proportion."
            )
    else:
        daily = {
            day: min(fine * prices[p] / p for p in _nearest(prices, target))
            for day, prices in by_day.items()
        }
        average, close = sum(daily.values(), Decimal(0)) / count, daily[latest]
        draft.find("gold-purity-adjustment")
        draft.note(
            "No single purity has a price on every day, so each day uses the nearest purity"
            " published that day, adjusted in proportion."
        )

    name = f"the {days}-day average"
    draft.note(
        f"The average uses the {count} closing prices given for the {days} calendar days"
        f" before {_day(valued_on)}."
    )
    if count < MIN_CLOSES:
        name = f"the average of the {count} closing prices given"
        draft.note(
            f"Fewer than {MIN_CLOSES} closing prices were given, so this is not a true"
            f" {days}-day average."
        )
    if (valued_on - latest).days > OLD_PRICE_DAYS:
        draft.note(f"The price is old: the latest closing price is from {_day(latest)}.")
    return _Worth(average, name, close, f"the previous close, of {_day(latest)}")


def _nearest(purities: Iterable[Decimal], target: Decimal) -> list[Decimal]:
    listed = list(purities)
    gap = min(abs(p - target) for p in listed)
    return [p for p in listed if abs(p - target) == gap]


def _current_value(draft: _Draft) -> _Value:
    method = draft.need_value("gold-valuation-method", _CurrentMethod)
    worth = _worth(draft, method.average_days, draft.loan.purity, lower_of=True)
    if worth.single is not None:
        draft.note(
            f"Uses {worth.single_name} alone. RBI uses the lower of the"
            f" {method.average_days}-day average and the previous close, so the real value"
            " may be lower."
        )
        return _Value(worth.single, worth.single_name, None, "", False, False)
    if worth.average is None or worth.close is None:
        missing = "average" if worth.average is None else "previous close"
        draft.note(f"The {missing} value was not given. RBI uses the lower of the two.")
    measures = [
        (amount, name)
        for amount, name in (
            (worth.average, worth.average_name),
            (worth.close, worth.close_name),
        )
        if amount is not None
    ]
    amount, name = min(measures)
    has_average = worth.average is not None
    return _Value(
        amount, name, worth.close, worth.close_name, name == worth.average_name, has_average
    )


def _older_value(draft: _Draft) -> _Value:
    method = draft.need_value("older-gold-valuation-method", _OlderMethod)
    carat, days = method.carat, method.average_days
    worth = _worth(draft, days, carat, lower_of=False)
    if draft.loan.purity is not None and draft.loan.purity > carat:
        draft.note(
            f"Gold above {_plain(carat)} carat is valued in proportion. RBI's older text"
            " covers only lower purity."
        )
    if worth.average is not None:
        if isinstance(draft.loan.gold, RupeeValues):
            draft.note(f"Assumes the average value given is based on {_plain(carat)} carat gold.")
        return _Value(worth.average, worth.average_name, None, "", True, True)
    amount, name = worth.single, worth.single_name
    if amount is None:
        amount, name = worth.close, worth.close_name
    if amount is None:
        raise _Stop("There is no gold value to use.")
    draft.note(
        f"Uses {name}. The older rules use the {days}-day average of {_plain(carat)} carat"
        " gold, which was not given."
    )
    return _Value(amount, name, None, "", False, False)


# The two scenarios


def _scenario(loan: Loan, rules: _Rules, rule_set: RuleSet) -> Scenario:
    current = rule_set is RuleSet.CURRENT
    draft = _Draft(loan, rules, loan.valued_on if current else loan.sanctioned_on)
    try:
        return _current(draft) if current else _older(draft)
    except _Stop as stop:
        return _finish(draft, rule_set, message=str(stop))


def _current(draft: _Draft) -> Scenario:
    loan = draft.loan
    start = draft.rules.first_day("ltv-limits")
    if start and loan.valued_on < start:
        raise _Stop(
            f"The current rules are not yet in force on this date ({_day(loan.valued_on)})."
            f" They start on {_day(start)}."
        )
    value = _current_value(draft)
    basis = _current_basis(draft)
    if basis is None:
        return _finish(
            draft, RuleSet.CURRENT, value,
            message="Enter the amount payable at maturity. The current rules use it for bullet"
            " loans.",
        )  # fmt: skip

    if loan.purpose is Purpose.INCOME:
        draft.need("no-ltv-limit-for-income-generating")
        if loan.agreement_limit is None:
            return _finish(
                draft, RuleSet.CURRENT, value, basis,
                message="RBI sets no limit for income-generating loans. Enter the limit in your"
                " loan agreement to see the top-up.",
            )  # fmt: skip
        draft.note("RBI sets no limit for income-generating loans, so your agreement's is used.")
        return _finish(draft, RuleSet.CURRENT, value, basis, limit=loan.agreement_limit)

    tiers = draft.need_value("ltv-limits", list[_Tier])
    draft.find("ltv-maintained-through-tenor")
    total = _tier_amount(draft, basis)
    rbi_limit = _tier_limit(tiers, total)
    limit = _apply_agreement(draft, rbi_limit)
    top_up = _top_up(loan, basis, value.amount, limit)
    _note_sanctioned(draft, tiers, total, basis, value.amount, limit)
    smaller = _smaller_top_up(draft, tiers, total, basis, value.amount, rbi_limit, top_up)
    return _finish(
        draft, RuleSet.CURRENT, value, basis, limit=limit, rbi_limit=rbi_limit, smaller=smaller
    )


def _current_basis(draft: _Draft) -> Decimal | None:
    """The amount the current rules measure: at maturity for a bullet loan."""
    loan = draft.loan
    if loan.repayment is not Repayment.BULLET:
        return loan.outstanding
    draft.need("bullet-loan-ltv-basis")
    draft.need("bullet-loan-tier-basis")
    if loan.payable_at_maturity is None:
        return None
    if loan.outstanding > loan.payable_at_maturity:
        draft.note(
            "You owe more today than the amount payable at maturity, so the larger amount is"
            " used. The loan may be overdue or carry extra charges. Check with your lender."
        )
        return loan.outstanding
    draft.note(
        "Assumes a part-payment cuts the amount payable at maturity by exactly that much."
        " Any interest saved would lower the top-up."
    )
    return loan.payable_at_maturity


def _tier_amount(draft: _Draft, basis: Decimal) -> Decimal:
    """The borrower's total, which picks the limit."""
    loan = draft.loan
    if loan.borrower_total is None:
        draft.note(
            "The borrower's total was not given, so the limit is based on this loan alone."
            " Other consumption loans with this lender could lower it."
        )
        return basis
    if loan.repayment is Repayment.BULLET and loan.payable_at_maturity is not None:
        # The total counts this loan at its maturity amount. Overdue, it counts at basis.
        return loan.borrower_total - loan.payable_at_maturity + basis
    return loan.borrower_total


def _tier(tiers: list[_Tier], amount: Decimal) -> _Tier:
    for tier in tiers:
        if tier.above_inr < amount and (tier.up_to_inr is None or amount <= tier.up_to_inr):
            return tier
    raise _Stop("Our rule ltv-limits does not cover this loan amount.")


def _tier_limit(tiers: list[_Tier], amount: Decimal) -> Decimal:
    return _tier(tiers, amount).max_ltv


def _apply_agreement(draft: _Draft, rbi_limit: Decimal) -> Decimal:
    own = draft.loan.agreement_limit
    if own is None or own == rbi_limit:
        return rbi_limit
    if own < rbi_limit:
        draft.note(
            f"Your agreement's limit of {_plain(own)}% is used, because it is lower than"
            f" RBI's {_plain(rbi_limit)}%."
        )
        return own
    draft.note(
        f"RBI's limit of {_plain(rbi_limit)}% is used, not your agreement's {_plain(own)}%,"
        " because a lender may not go above RBI's."
    )
    return rbi_limit


def _note_sanctioned(
    draft: _Draft,
    tiers: list[_Tier],
    total: Decimal,
    basis: Decimal,
    value: Decimal,
    limit: Decimal,
) -> None:
    """RBI does not say whether the sanctioned or the outstanding amount picks the tier."""
    loan = draft.loan
    if loan.repayment is Repayment.BULLET:
        return
    note = "The limit is picked by the outstanding amount. RBI does not say this plainly."
    if loan.sanctioned_amount is None:
        draft.note(f"{note} If your lender uses the sanctioned amount, the limit may differ.")
        return
    other_total = total - loan.outstanding + loan.sanctioned_amount
    if _tier(tiers, other_total) is _tier(tiers, total):
        return
    other = _tier_limit(tiers, other_total)
    if loan.agreement_limit is not None:
        other = min(other, loan.agreement_limit)
    if other == limit:
        return
    top_up = _top_up(loan, basis, value, other)
    draft.note(
        f"{note} If your lender uses the sanctioned amount, the limit is {_plain(other)}% and"
        f" the top-up is {_rupees(top_up)}."
    )


def _smaller_top_up(
    draft: _Draft,
    tiers: list[_Tier],
    total: Decimal,
    basis: Decimal,
    value: Decimal,
    rbi_limit: Decimal,
    top_up: Decimal,
) -> Decimal | None:
    """A smaller payment that is enough because it reaches a tier with a higher limit."""
    best: tuple[Decimal, Decimal] | None = None
    for tier in tiers:
        if tier.up_to_inr is None or tier.up_to_inr >= total or tier.max_ltv <= rbi_limit:
            continue
        limit = min(tier.max_ltv, draft.loan.agreement_limit or tier.max_ltv)
        needed = max(total - tier.up_to_inr, _short(basis, value, limit))
        amount = _round(needed, _RUPEE, ROUND_CEILING)
        if amount < top_up and (best is None or amount < best[0]):
            best = amount, limit
    if best is None:
        return None
    draft.note(
        f"The minimum may be lower. Paying {_rupees(best[0])} would bring the borrower's total"
        f" down to where the limit is {_plain(best[1])}%, if your lender applies it at once."
    )
    return best[0]


def _older(draft: _Draft) -> Scenario:
    loan = draft.loan
    limit_fact = draft.need("older-ltv-limit")
    value = _older_value(draft)
    if (start := draft.rules.first_day("ltv-limits")) and loan.valued_on >= start:
        draft.note(
            f"RBI's current text does not say whether loans sanctioned before {_day(start)}"
            " keep the older limit. Ask your lender which one it applies."
        )

    if loan.farm is Farm.YES and draft.find("older-bank-farm-loans"):
        del draft.used["older-ltv-limit"]
        draft.note("LTV here is the outstanding amount, including accrued interest.")
        return _finish(
            draft, RuleSet.OLDER, value, loan.outstanding,
            message="Banks reportedly set their own limit on farm loans under the older rules,"
            " so no top-up is given. Ask your bank for its limit.",
        )  # fmt: skip
    if loan.farm is Farm.YES:
        draft.note("The older circular does not mention farm loans.")
    if loan.farm is Farm.UNKNOWN and loan.purpose is Purpose.INCOME:
        draft.note(
            "You did not say whether this is a farm loan, so it is treated as not one. A farm"
            " loan may have had a different limit."
        )

    if not draft.find("older-ltv-maintained"):
        draft.find("older-nbfc-ltv-practice")
        draft.note(
            "Assumes LTV is measured on the outstanding amount, including accrued interest."
            " Our sources do not confirm this for this loan."
        )
        draft.note(
            "Assumes the limit applies through the whole loan, not only when it was given."
            " Our sources do not confirm this for this loan."
        )
    rbi_limit = draft.need_value("older-ltv-limit", Decimal)
    following = draft.rules.next_after(limit_fact)
    if following and loan.valued_on > limit_fact.ends:
        try:
            lowered = TypeAdapter(Decimal).validate_python(following.value) < rbi_limit
        except ValidationError:
            lowered = False
        if lowered:
            draft.note(
                f"The {_plain(rbi_limit)}% limit was for loans sanctioned up to"
                f" {_day(limit_fact.ends)}. RBI's circular does not say what happens to those"
                " loans after that."
            )
    limit = _apply_agreement(draft, rbi_limit)
    return _finish(draft, RuleSet.OLDER, value, loan.outstanding, limit=limit, rbi_limit=rbi_limit)


# Working out the figures


def _short(basis: Decimal, value: Decimal, limit: Decimal) -> Decimal:
    """How far the loan is over its limit, in rupees. Zero if it is not."""
    return max(Decimal(0), _clean(basis - limit * value / _HUNDRED))


def _top_up(loan: Loan, basis: Decimal, value: Decimal, limit: Decimal) -> Decimal:
    most = _round(loan.outstanding, _RUPEE, ROUND_CEILING)
    return min(_round(_short(basis, value, limit), _RUPEE, ROUND_CEILING), most)


def _finish(
    draft: _Draft,
    rule_set: RuleSet,
    value: _Value | None = None,
    basis: Decimal | None = None,
    *,
    limit: Decimal | None = None,
    rbi_limit: Decimal | None = None,
    smaller: Decimal | None = None,
    message: str | None = None,
) -> Scenario:
    """Round and gather whatever could be worked out."""
    loan = draft.loan
    ltv = lowest = top_up = extra = grams = fall = fall_from = over = None
    if value and basis is not None:
        ltv = _round(basis * _HUNDRED / value.amount, _CENT, ROUND_CEILING)
        if limit is not None:
            lowest = basis * _HUNDRED / limit
            short = _short(basis, value.amount, limit)
            over = short > 0
            top_up = _top_up(loan, basis, value.amount, limit)
            extra, grams = _extra_gold(draft, basis, value.amount, limit, over)
            if not over:
                fall, fall_from = _further_fall(draft, value, basis, limit)
            if short > loan.outstanding:
                draft.note(
                    "The top-up is held at the full amount outstanding today, plus any closing"
                    " charges. Ask your lender for the exact closing amount."
                )
    return Scenario(
        rules=rule_set,
        message=message,
        gold_value=_round(value.amount, _CENT, ROUND_FLOOR) if value else None,
        value_basis=value.basis if value else None,
        ltv=ltv,
        rbi_limit=rbi_limit,
        agreement_limit=loan.agreement_limit,
        limit_used=limit,
        lowest_value=lowest,
        top_up=top_up,
        smaller_top_up=smaller,
        extra_gold_value=extra,
        extra_gold_grams=grams,
        over_limit=over,
        further_fall=fall,
        fall_measured_from=fall_from,
        facts=tuple(FactUsed(f.id, f.confidence) for f in draft.used.values()),
        assumptions=tuple(draft.notes),
    )


def _extra_gold(
    draft: _Draft, basis: Decimal, value: Decimal, limit: Decimal, over: bool
) -> tuple[Decimal, Decimal | None]:
    """The gold to add instead of cash, in rupees and in grams of the pledged purity."""
    needed = _clean(basis * _HUNDRED / limit - value) if over else Decimal(0)
    extra = _round(needed, _CENT, ROUND_CEILING)
    if isinstance(draft.loan.gold, RupeeValues) or draft.loan.net_weight is None:
        draft.note("Grams of extra gold are left out, because no rate per gram was given.")
        return extra, None
    return extra, _round(needed * draft.loan.net_weight / value, _CENT, ROUND_CEILING)


def _further_fall(
    draft: _Draft, value: _Value, basis: Decimal, limit: Decimal
) -> tuple[Decimal, str]:
    """The fall, in per cent, that uses up the room left under the limit."""
    start, name = value.amount, value.basis
    if value.close is not None:
        start, name = value.close, value.close_name
        if value.has_average:
            draft.note(
                "The further fall is measured from the previous close. The average can also"
                " cause a breach later."
            )
    elif value.is_average:
        draft.note(
            "The further fall is in the average, not in today's price. A price fall takes time"
            " to feed through to the average."
        )
    lowest = basis * _HUNDRED / limit
    left = max(Decimal(0), _clean(_HUNDRED - _HUNDRED * lowest / start))
    return _round(left, _CENT, ROUND_FLOOR), name


def _clean(amount: Decimal) -> Decimal:
    return amount.quantize(_DUST)


def _round(amount: Decimal, unit: Decimal, rounding: str) -> Decimal:
    return _clean(amount).quantize(unit, rounding=rounding)


# Wording


def _day(day: date) -> str:
    return f"{day.day} {day:%B} {day.year}"


def _plain(number: Decimal) -> str:
    text = f"{number:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _rupees(amount: Decimal) -> str:
    """Whole rupees with Indian commas, such as ₹1,50,000."""
    digits = f"{amount:.0f}"
    head, tail = digits[:-3], digits[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"₹{tail}"
