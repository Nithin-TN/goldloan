"""The numbers a borrower's result depends on, typed in by hand from the sources.

The build checks that each number is in its quote, but it cannot see two swapped. So do not
read these from facts/, and do not change one without opening the source again.
"""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from goldloan.duty import DutyTable, Rate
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


# Import duty in per cent: first day, basic, cess, surcharge on the basic duty, total.
# Sources, opened on 2026-12-23, are the documents cited in facts/gold-duty.yaml.
DUTY: list[tuple[date, str, str, str, str]] = [
    (date(2012, 1, 17), "2", "0", "0", "2"),
    (date(2012, 3, 17), "4", "0", "0", "4"),
    (date(2013, 1, 21), "6", "0", "0", "6"),
    (date(2013, 6, 5), "8", "0", "0", "8"),
    (date(2013, 8, 13), "10", "0", "0", "10"),
    (date(2018, 2, 2), "10", "0", "3", "10.3"),
    (date(2019, 7, 6), "12.5", "0", "3", "12.875"),
    (date(2021, 2, 2), "7.5", "2.5", "10", "10.75"),
    (date(2022, 6, 30), "12.5", "2.5", "0", "15"),
    (date(2023, 2, 2), "10", "5", "0", "15"),
    (date(2024, 7, 24), "5", "1", "0", "6"),
    (date(2026, 5, 13), "10", "5", "0", "15"),
]


@pytest.mark.parametrize("row", range(len(DUTY)))
def test_import_duty_from_its_first_day_to_its_last(row: int) -> None:
    start, *expected = DUTY[row]
    end = DUTY[row + 1][0] - timedelta(days=1) if row + 1 < len(DUTY) else date(2026, 12, 23)
    for day in (start, end):
        rate = DutyTable(FACTS).on(day)
        assert isinstance(rate, Rate)
        found = [rate.basic, rate.cess, rate.surcharge, rate.total]
        assert found == [Decimal(number) for number in expected]


def test_duty_read_only_in_reprints_is_not_called_verified() -> None:
    reported = {(f.id, f.starts) for f in FACTS if f.topic == "Import duty"} - {
        (f.id, f.starts) for f in FACTS if f.confidence == "verified"
    }
    assert reported == {
        ("gold-basic-duty", date(2022, 6, 30)),
        ("gold-import-surcharge", date(2022, 6, 30)),
        ("gold-basic-duty", date(2026, 5, 13)),
        ("gold-import-cess", date(2026, 5, 13)),
        ("gold-older-education-cess", date(2012, 1, 17)),
    }
