"""The numbers a borrower's result depends on, typed in by hand from the sources.

The build checks that each number is in its quote, but it cannot see two swapped. So do not
read these from facts/, and do not change one without opening the source again.
"""

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from goldloan.facts import Lender, load_facts

FACTS = load_facts(Path(__file__).parent.parent / "facts", today=date(2026, 12, 23))
ALL = set(Lender)
OLDER = {Lender.COMMERCIAL_BANK, Lender.NBFC}

# Every source below was opened on 2026-12-23.
CURRENT: dict[str, Any] = {
    # Commercial Banks Credit Facilities, paragraph 44
    "ltv-limits": [
        {"above_inr": 0, "up_to_inr": 250000, "max_ltv": 85},
        {"above_inr": 250000, "up_to_inr": 500000, "max_ltv": 80},
        {"above_inr": 500000, "up_to_inr": None, "max_ltv": 75},
    ],
    # Paragraph 41
    "gold-valuation-method": {
        "method": "lower_of",
        "inputs": ["average_close", "preceding_day_close"],
        "average_days": 30,
    },
    # Paragraph 39, in months
    "bullet-loan-tenor": 12,
    # Commercial Banks Responsible Business Conduct, paragraph 382
    "auction-reserve-price": {"first_auctions": 90, "after_two_failed": 85},
    # Paragraphs 377 and 385, in working days
    "collateral-release-time": 7,
    "auction-surplus-refund": 7,
    # Paragraph 388, in rupees a day
    "late-release-compensation": 5000,
}
# RBI/2013-14/453 paragraphs 2 and 3 for banks; 435 paragraph 2(i) and 260 2(iii) for NBFCs
BEFORE: dict[str, Any] = {
    "older-ltv-limit": 75,
    "older-gold-valuation-method": {"method": "average_close", "average_days": 30, "carat": 22},
}


def values(fact_id: str, on: date) -> dict[Lender | None, Any]:
    return {f.lender: f.value for f in FACTS if f.id == fact_id and f.starts <= on <= f.ends}


@pytest.mark.parametrize("fact_id", CURRENT)
def test_current_rules(fact_id: str) -> None:
    assert values(fact_id, date(2026, 12, 23)) == dict.fromkeys(ALL, CURRENT[fact_id])


@pytest.mark.parametrize("fact_id", BEFORE)
def test_older_rules(fact_id: str) -> None:
    assert values(fact_id, date(2025, 1, 1)) == dict.fromkeys(OLDER, BEFORE[fact_id])


@pytest.mark.parametrize(
    ("sanctioned", "limit"),
    [
        (date(2020, 8, 5), 75),
        (date(2020, 8, 6), 90),
        (date(2021, 3, 31), 90),
        (date(2021, 4, 1), 75),
        (date(2026, 3, 31), 75),
    ],
)
def test_bank_limit_through_the_2020_relaxation(sanctioned: date, limit: int) -> None:
    # RBI/2020-21/19 paragraph 2. It covers banks only, so the NBFC limit does not move.
    assert values("older-ltv-limit", sanctioned) == {
        Lender.COMMERCIAL_BANK: limit,
        Lender.NBFC: 75,
    }
