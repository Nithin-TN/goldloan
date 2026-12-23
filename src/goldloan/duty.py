"""Import duty on standard gold bars, by day, worked out from the facts.

Pure. The surcharge is a share of the basic duty, not of the gold, so the total is
basic + cess + basic x surcharge / 100.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from goldloan.facts import Confidence, Fact

BASIC = "gold-basic-duty"
CESS = "gold-import-cess"
SURCHARGE = "gold-import-surcharge"
UNPROVEN_CESS = "gold-older-education-cess"
PARTS = (BASIC, CESS, SURCHARGE)


@dataclass(frozen=True)
class Rate:
    """The duty on one day, in per cent."""

    basic: Decimal
    cess: Decimal
    surcharge: Decimal  # per cent of the basic duty
    reported: bool  # at least one part was read only in a reprint
    older_cess_unproven: bool  # the total may be slightly low

    @property
    def total(self) -> Decimal:
        return self.basic + self.cess + self.basic * self.surcharge / 100

    @property
    def factor(self) -> Decimal:
        return 1 + self.total / 100


class DutyTable:
    def __init__(self, facts: Iterable[Fact]) -> None:
        self._versions: dict[str, list[Fact]] = {}
        for fact in sorted(facts, key=lambda f: f.starts):
            if fact.id in (*PARTS, UNPROVEN_CESS):
                self._versions.setdefault(fact.id, []).append(fact)

    def on(self, day: date) -> Rate | str:
        """The duty on a day, or a message saying why there is none. Never a silent zero."""
        values: list[Decimal] = []
        reported = False
        for part in PARTS:
            versions = self._versions.get(part, [])
            if not versions:
                return f"The duty facts have no {part}."
            fact = next((f for f in versions if f.starts <= day <= f.ends), None)
            if fact is None:
                # The cess began in 2021 and the surcharge in 2018. Before then they did not
                # exist, so zero is right. Basic duty always applied, so its absence is a gap.
                # So is a first version that replaces an older one: the older one is missing.
                first = versions[0]
                if part != BASIC and day < first.starts and first.supersedes is None:
                    values.append(Decimal(0))
                    continue
                return f"We have no {part} for {day}."
            try:
                value = Decimal(str(fact.value))
            except InvalidOperation:
                return f"The {part} for {day} is not a number."
            if not 0 <= value <= 100:
                return f"The {part} for {day} is not a percentage."
            values.append(value)
            reported |= fact.confidence is not Confidence.VERIFIED
        unproven = any(f.starts <= day <= f.ends for f in self._versions.get(UNPROVEN_CESS, []))
        return Rate(*values, reported=reported, older_cess_unproven=unproven)
