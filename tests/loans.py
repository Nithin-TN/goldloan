"""Builders shared by the loan tests."""

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from goldloan.facts import Lender, load_facts
from goldloan.loan import Loan, Purpose, Repayment, Result, RuleSet, RupeeValues, Scenario, assess

FACTS = load_facts(Path(__file__).parent.parent / "facts", today=date(2026, 12, 23))
NEW = date(2026, 6, 1)  # sanctioned under the current rules
VALUED = date(2026, 12, 23)
D = Decimal


def loan(outstanding: int | str, gold: Any, **changes: Any) -> Loan:
    """An NBFC consumption loan, not bullet, from 1 June 2026, unless changed."""
    fields: dict[str, Any] = {
        "lender": Lender.NBFC,
        "sanctioned_on": NEW,
        "valued_on": VALUED,
        "repayment": Repayment.OTHER,
        "purpose": Purpose.CONSUMPTION,
        "outstanding": D(outstanding),
        "gold": gold,
    }
    return Loan(**(fields | changes))


def single(value: int | str) -> RupeeValues:
    return RupeeValues(single=D(value))


def both(average: int | str, close: int | str) -> RupeeValues:
    return RupeeValues(average=D(average), previous_close=D(close))


def run(outstanding: int | str, gold: Any, **changes: Any) -> Result:
    return assess(loan(outstanding, gold, **changes), FACTS)


def current(result: Result) -> Scenario:
    return _pick(result, RuleSet.CURRENT)


def older(result: Result) -> Scenario:
    return _pick(result, RuleSet.OLDER)


def _pick(result: Result, rules: RuleSet) -> Scenario:
    assert result.message is None, result.message
    (found,) = [s for s in result.scenarios if s.rules is rules]
    return found


def said(scenario: Scenario, text: str) -> bool:
    return any(text in note for note in scenario.assumptions)
