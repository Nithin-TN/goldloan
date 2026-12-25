"""A made-up nbp.pl and Federal Reserve for the daily job. No real price is used."""

import json
import re
import urllib.error
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from email.message import Message

import numpy as np

from goldloan.price_store import MAX_DAYS
from goldloan.prices import Series

WEDNESDAY = date(2026, 12, 16)


class Market:
    def __init__(self, last: date = WEDNESDAY, days: int = 520, seed: int = 3) -> None:
        self.asked: list[str] = []
        self.waits: list[float] = []
        self.down: tuple[str, ...] = ()
        self.code = 0  # answer everything with this error
        self.today: date | None = None  # nbp.pl refuses a range that ends after its own day
        self.garbage: bytes | None = None
        self.values: dict[Series, dict[date, Decimal]] = {series: {} for series in Series}
        self._rng = np.random.default_rng(seed)
        self._level = 412.0
        for n in range(days, -1, -1):
            self.add(last - timedelta(days=n))

    def add(self, day: date, *, move: float | None = None, gap: float = 0.0) -> None:
        """One more publication day. gap is how far H.10 is from nbp.pl, in per cent."""
        if day.weekday() > 4:
            return
        self._level *= float(np.exp(self._rng.normal(0, 0.011))) if move is None else 1 + move
        rupee = Decimal(f"{0.0413 * float(np.exp(self._rng.normal(0, 0.004))):.6f}")
        dollar = Decimal(f"{3.7177 * float(np.exp(self._rng.normal(0, 0.004))):.4f}")
        self.values[Series.GOLD][day] = Decimal(f"{self._level:.2f}")
        self.values[Series.RUPEE][day] = rupee
        self.values[Series.DOLLAR][day] = dollar
        self.values[Series.H10][day] = round(dollar / rupee * Decimal(1 + gap / 100), 4)

    def drop(self, day: date, *series: Series) -> None:
        for each in series or tuple(Series):
            self.values[each].pop(day, None)

    def get(self, url: str) -> bytes | None:
        self.asked.append(url)
        if self.code:
            raise urllib.error.HTTPError(url, self.code, "no", Message(), None)
        if any(part in url for part in self.down):
            raise urllib.error.URLError("no route")
        if "federalreserve" in url:
            rows = "".join(
                f"<tr><th>{day:%d-%b-%y}</th><td>{rate}</td></tr>".upper()
                for day, rate in self.values[Series.H10].items()
            )
            return f"(Rates in Indian rupees per U.S. dollar)<table>{rows}</table>".encode()
        if self.garbage is not None:
            return self.garbage
        found = re.search(r"/(\d{4}-\d\d-\d\d)/(\d{4}-\d\d-\d\d)/", url)
        assert found
        first, last = map(date.fromisoformat, found.groups())
        assert (last - first).days < MAX_DAYS
        if self.today and last > self.today:
            raise urllib.error.HTTPError(url, 400, "Bad Request", Message(), None)
        gold = "cenyzlota" in url
        series = Series.GOLD if gold else Series.RUPEE if "/inr/" in url else Series.DOLLAR
        kept = {d: v for d, v in self.values[series].items() if first <= d <= last}
        if not kept:
            return None
        names = ("data", "cena") if gold else ("effectiveDate", "mid")
        rows = [{names[0]: str(d), names[1]: float(v)} for d, v in kept.items()]
        return json.dumps(rows if gold else {"rates": rows}).encode()

    @property
    def sleep(self) -> Callable[[float], None]:
        return self.waits.append
