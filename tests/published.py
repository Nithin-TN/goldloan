"""Four made-up published files, as the daily job leaves them after two forecast days."""

import json
from datetime import date, timedelta
from functools import cache
from typing import Any

from loans import FACTS
from made_up import book_of, random_prices

from goldloan import daily, record, table
from goldloan.forecast import FINAL, SHIPS

DAY_1, DAY_2 = date(2026, 12, 21), date(2026, 12, 22)  # a Monday and a Tuesday
COMMIT = "a" * 40


def as_bytes(content: object) -> bytes:
    return (json.dumps(content, indent=1) + "\n").encode()


@cache
def _limits() -> dict[str, list[list[float]]]:
    """In order, as the real ones are: higher for higher odds, lower for later days."""
    row = [0.8 + 0.2 * n / len(table.LEVELS) for n in range(len(table.LEVELS))]
    return {
        name: [[round(x - day / 1000, 6) for x in row] for day in range(table.DAYS)]
        for name in table.RULES
    }


def made_table(on: date = DAY_2) -> dict[str, Any]:
    """The top fields come from the real code, so a field added there is noticed here."""
    prices = random_prices(400)
    book = book_of(prices, DAY_2)
    settings = FINAL.__class__(250, 0.97, 0.967, paths=2_000)
    made = table.make(book, FACTS, settings, on=DAY_2, commit=COMMIT, h10_checked=True).table
    return made | {"forecast_date": str(on), "limits": _limits()}


def made_status(on: date = DAY_2) -> dict[str, Any]:
    good = {"forecast_date": str(on), "price_published_on": str(on), "commit": COMMIT}
    run: dict[str, Any] = {
        "date": str(on), "result": "published", "reason": None, "warnings": [], "commit": COMMIT
    }  # fmt: skip
    return {
        "format": 1, "last_run": run, "last_good": good, "missed_weekdays": [],
        "facts_to_recheck": [],
    }  # fmt: skip


def made_forecasts(*days: date) -> str:
    text = ""
    for on in days or (DAY_1, DAY_2):
        odds = [
            table.RecordOdds(rules, room, period, 0.123456)
            for rules in table.RULES
            for room in table.ROOMS
            for period in table.HORIZONS
        ]
        text = record.add_forecast(
            text, odds, on=on, model=str(SHIPS), settings=FINAL, commit=COMMIT
        )
    return text


def outcome(on: date = DAY_1, *, days: int = 30, result: str = "no", note: str = "") -> str:
    return f"{on},current,5,{days},{result},{note},{on + timedelta(days=days)}\n"


OUTCOMES = "forecast_date,rules,room,days,outcome,note,filled_on\n"


@cache
def published() -> dict[str, bytes]:
    return {
        daily.TABLE: as_bytes(made_table()),
        daily.STATUS: as_bytes(made_status()),
        daily.FORECASTS: made_forecasts().encode(),
        daily.OUTCOMES: (OUTCOMES + outcome()).encode(),
    }
