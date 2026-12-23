"""The saved table: model A's odds for any loan, so that a website never runs a simulation.

Pure: no files, network or clock. For each set of rules and each day from 1 to 90, the table
holds the limit price at which the odds reach 1 per cent, 1.4 per cent and so on to 99. A limit
price is the 24 carat price per gram below which the loan is over its limit, as a share of the
last close, so the table holds no price. Reading between two levels cannot be out by more than the
gap between them, 0.4 points, apart from rounding.
"""

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any, cast

import numpy as np

from goldloan.backtest import ROOMS, recent, value_of
from goldloan.facts import Fact, Lender
from goldloan.forecast import (
    HORIZONS,
    NO_MATURITY_NOTE,
    OUR_PRICES,
    SHIPS,
    TOLERANCE,
    TOO_OLD,
    Floats,
    Known,
    Outlook,
    Settings,
    forecast,
    gold_values,
    in_words,
    known_on,
    lowest_prices,
    outlook_for,
    over_limit,
)
from goldloan.loan import Loan, Purpose, Repayment, RuleSet
from goldloan.prices import NO_PRICE, OLD_AFTER, Book

FORMAT = 1
DAYS = max(HORIZONS)
LEVELS = tuple(round(0.01 + 0.004 * n, 3) for n in range(246))  # 1 to 99 per cent
WIDEST = 0.005  # the table must agree with forecast() this closely
RULES = {"current": RuleSet.CURRENT, "older": RuleSet.OLDER}
_FINE = 1e10  # a price that many paths share must be kept almost exactly
_USUAL, _SHORT = 1e6, 1e5  # the others; the shorter one keeps the file small
_ROOMY = 4e-5  # levels this far apart lose at most 0.1 points to the shorter rounding

NOT_CHECKED_NOTE = (
    "The exchange rate could not be checked against the US Federal Reserve's this time, so a wrong"
    " rupee rate would not have been noticed."
)
HOW_TO_READ = (
    "share = the 24 carat price per gram below which the loan is over its limit / the last close"
    " per gram. With a lender's typed rate, use that rate, at the same purity, as the last close.",
    "limit = share x (1 - tolerance). If value_share for the rules is below limit, the loan is"
    " already over today: show the top-up, not odds.",
    "limits[rules][day - 1] has one limit price for each of the levels. Take the first that is not"
    " below limit, and read the odds on a straight line from the level before it.",
    "At or below the first limit, say less than 1 in 100. Above the last, more than 99 in 100.",
    "Day 1 is the day after forecast_date. If a loan matures earlier, use its maturity day.",
    "After prices_old_after, say that prices are old. After no_odds_after, show no odds.",
    "On a later day than forecast_date, find the day by its date and show the end date. Do not go"
    " past day 90. Today's value and the odds are still those of forecast_date, so say so.",
)


class TableError(Exception):
    """The table cannot be made or used. The message never holds a price."""


# Making it


@dataclass(frozen=True)
class RecordOdds:
    """Odds straight from the simulation, for the accuracy record."""

    rules: str
    room: int  # per cent of the value on the forecast date
    days: int
    odds: float


@dataclass(frozen=True)
class Made:
    table: dict[str, Any]
    record: tuple[RecordOdds, ...]


def simulate(known: Known, settings: Settings) -> tuple[Outlook, Floats]:
    """The days to check, and every path's closes. The same ones that forecast() uses."""
    outlook = outlook_for(known, recent(known), settings, None)
    paths = outlook.paths[SHIPS]
    if isinstance(paths, str):
        raise TableError(paths)
    past = np.broadcast_to(outlook.history[:, None], (len(outlook.history), paths.shape[1]))
    return outlook, np.concatenate([past, paths * outlook.history[-1]])


def make(
    book: Book,
    facts: Sequence[Fact],
    settings: Settings,
    *,
    on: date,
    commit: str,
    h10_checked: bool,
) -> Made:
    """The table for one forecast date. forecast() decides whether there can be odds at all."""
    known = known_on(book, on)
    if not known.estimates:
        raise TableError(NO_PRICE)
    probe = forecast(probe_loan(known, 50), book, facts, settings, on=on)
    if probe.message:
        raise TableError(probe.message)
    outlook, closes = simulate(known, settings)
    last = float(outlook.history[-1])
    dates = known.estimates[-1].dates
    notes = [note for note in probe.notes if note != NO_MATURITY_NOTE]
    if not h10_checked:
        notes.insert(0, NOT_CHECKED_NOTE)
    table: dict[str, Any] = {
        "format": FORMAT,
        "forecast_date": str(on),
        "price_published_on": str(dates.published_on),
        "last_close_date": str(dates.price_date),
        "prices_old_after": str(dates.published_on + timedelta(days=OLD_AFTER)),
        "no_odds_after": str(dates.published_on + timedelta(days=TOO_OLD)),
        "h10_checked": h10_checked,
        "model": str(SHIPS),
        "settings": asdict(settings),
        "commit": commit,
        "closes_in_average": len(outlook.history),
        "average_share": _floor(float(outlook.history.mean()) / last, _FINE),
        "value_share": {
            name: _floor(value_of(outlook.history, rules) / last, _FINE)
            for name, rules in RULES.items()
        },
        "tolerance": TOLERANCE,
        "credit": next(note for note in notes if note.startswith("Source: ")),
        "notes": notes,
        "how_to_read": list(HOW_TO_READ),
        "levels": list(LEVELS),
        "limits": {
            name: limit_shares(closes, outlook, rules).tolist() for name, rules in RULES.items()
        },
    }
    record: list[RecordOdds] = []
    for name, rules in RULES.items():
        value = value_of(outlook.history, rules)
        for room in ROOMS:
            limit = value * (1 - room / 100)
            over = over_limit(closes, outlook.days, [limit] * len(outlook.days), rules)
            record += [
                RecordOdds(name, room, days, float(over[:days].any(axis=0).mean()))
                for days in HORIZONS
            ]
    return Made(table, tuple(record))


def limit_shares(closes: Floats, outlook: Outlook, rules: RuleSet) -> Floats:
    """One row per day, one column per level.

    By a given day, a loan has gone over if the lowest value so far is below its limit. So the
    limit for a level is the lowest value that this share of paths has fallen below.
    """
    count = closes.shape[1]
    places = [math.floor(level * count + 1e-6) for level in LEVELS]
    last = float(outlook.history[-1])
    lowest: Floats = np.full(count, np.inf)
    exact = np.empty((len(outlook.days), len(LEVELS)))
    for row, value in enumerate(gold_values(closes, outlook.days, rules)):
        np.minimum(lowest, value, out=lowest)
        exact[row] = np.sort(lowest)[places] / last
    return tidy(exact)


def tidy(exact: Floats) -> Floats:
    """Rounded down, and still in order: never lower for a higher level, or higher on a later day.

    A price that several levels share is a jump in the odds, so it keeps more places: a loan
    exactly at it must get the lower odds.
    """
    shared = np.zeros(exact.shape, dtype=np.bool_)
    same = exact[:, 1:] == exact[:, :-1]
    shared[:, 1:] |= same
    shared[:, :-1] |= same
    gaps = np.diff(exact, axis=1)
    closest = np.where(same, np.inf, gaps).min(axis=1, keepdims=True)
    places = np.where(closest >= _ROOMY, _SHORT, _USUAL)
    rounded = np.where(shared, np.floor(exact * _FINE) / _FINE, np.floor(exact * places) / places)
    # Taking the highest so far only undoes rounding. It never goes above the exact value.
    rounded = np.maximum.accumulate(rounded[::-1], axis=0)[::-1]
    return np.maximum.accumulate(rounded, axis=1)


def _floor(share: float, places: float) -> float:
    return math.floor(share * places) / places


# Reading it. The website will do the same in TypeScript.


class Side(StrEnum):
    OVER_TODAY = "already over today"
    BELOW = "below the first level"
    INSIDE = "inside"
    ABOVE = "above the last level"


@dataclass(frozen=True)
class Reading:
    side: Side
    odds: float | None  # only inside the table
    text: str


def read(table: Mapping[str, Any], rules: str, days: int, share: float) -> Reading:
    """The odds of going over by a day of the table, for a limit at this share of the last close.

    Exactly at a price that many paths share, the odds are those just below the jump.
    """
    if not 1 <= days <= DAYS:
        raise TableError(f"The table covers 1 to {DAYS} days, not {days}.")
    limit = share * (1 - TOLERANCE)
    if table["value_share"][rules] < limit:
        return Reading(Side.OVER_TODAY, None, "This loan is already over its limit today.")
    levels: list[float] = table["levels"]
    limits: list[float] = table["limits"][rules][days - 1]
    if limit <= limits[0]:
        return Reading(Side.BELOW, None, in_words(0))
    if limit > limits[-1]:
        return Reading(Side.ABOVE, None, in_words(1))
    place = next(i for i, price in enumerate(limits) if price >= limit)
    low, high = limits[place - 1], limits[place]
    part = (limit - low) / (high - low)
    odds = levels[place - 1] + part * (levels[place] - levels[place - 1])
    return Reading(Side.INSIDE, odds, in_words(odds))


def day_for(table: Mapping[str, Any], end: date) -> int:
    """The day of the table for a period that ends on this date, or on its last day if later."""
    return min((end - date.fromisoformat(table["forecast_date"])).days, DAYS)


# Checking it, before it may replace the last good one


def problems(table: Mapping[str, Any]) -> list[str]:
    """What is wrong with the table by itself. A large fall is never a reason."""
    try:
        return _problems(table)
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        return [f"The table is not in the expected form ({type(error).__name__})."]


def _problems(table: Mapping[str, Any]) -> list[str]:
    found: list[str] = []

    def need(good: bool, message: str) -> None:
        if not good:
            found.append(message)

    need(table["format"] == FORMAT, "The format version is wrong.")
    on, published, close, old, end = (
        date.fromisoformat(table[name])
        for name in (
            "forecast_date",
            "price_published_on",
            "last_close_date",
            "prices_old_after",
            "no_odds_after",
        )
    )
    need(close < published <= on <= end, "The dates are not in order, or the price is too old.")
    need((old - published).days == OLD_AFTER, "The date when prices count as old is wrong.")
    need((end - published).days == TOO_OLD, "The date after which there are no odds is wrong.")
    need(table["model"] == SHIPS, "It is not from the model that ships.")
    need(bool(re.fullmatch(r"[0-9a-f]{40}", table["commit"])), "The commit is missing.")
    credit = table["credit"]
    need(credit.startswith("Source: nbp.pl.") and credit in table["notes"], "No source line.")
    need(
        table["h10_checked"] is not (NOT_CHECKED_NOTE in table["notes"]),
        "The note on the exchange-rate check does not match.",
    )
    shares = [table["average_share"], *(table["value_share"][name] for name in RULES)]
    need(all(math.isfinite(s) and s > 0 for s in shares), "Today's value is not usable.")
    average = table["average_share"]
    right = {"current": min(average, 1), "older": average}
    need(table["value_share"] == right, "Today's value does not follow the rules.")
    need(table["levels"] == list(LEVELS), "The levels are wrong.")
    need(set(table["limits"]) == set(RULES), "A set of rules is missing.")
    for name in RULES:
        limits = np.array(table["limits"][name], dtype=np.float64)
        if limits.shape != (DAYS, len(LEVELS)):
            found.append(f"{name}: days or levels are missing.")
            continue
        need(bool(np.isfinite(limits).all() and (limits > 0).all()), f"{name}: unusable limits.")
        need(bool((np.diff(limits, axis=1) >= 0).all()), f"{name}: odds rise with more room.")
        need(bool((np.diff(limits, axis=0) <= 0).all()), f"{name}: odds fall with more days.")
    return found


def probe_loan(known: Known, room: int, *, rules: RuleSet = RuleSet.CURRENT) -> Loan:
    """A made-up loan with room for about this fall, in per cent, under one set of rules.

    Older rules allow 75 per cent of the value, and the current ones 85 for a small loan. The
    exact limit is read from loan.py afterwards.
    """
    history = np.array([float(e.per_gram) for e in recent(known)] or [1.0])
    allowed = 0.85 if rules is RuleSet.CURRENT else 0.75
    owed = value_of(history, rules) * 10 * allowed * (1 - room / 100)
    return Loan(
        lender=Lender.NBFC,
        sanctioned_on=date(2025, 6, 1),
        valued_on=known.on,
        repayment=Repayment.OTHER,
        purpose=Purpose.CONSUMPTION,
        outstanding=Decimal(f"{owed:.2f}"),
        gold=OUR_PRICES,
        net_weight=Decimal(10),
        purity=Decimal(24),
    )


def disagreements(
    table: Mapping[str, Any], book: Book, facts: Sequence[Fact], settings: Settings
) -> list[str]:
    """Where the table and forecast() differ too much, for a few made-up loans."""
    on = date.fromisoformat(table["forecast_date"])
    known = known_on(book, on)
    last = float(known.estimates[-1].per_gram)
    found: list[str] = []
    compared = 0
    for rules, room in ((r, n) for r in RuleSet for n in (3, 10, 20)):
        loan = probe_loan(known, room, rules=rules)
        for matures_on in (None, on + timedelta(days=45)):
            result = forecast(loan, book, facts, settings, on=on, matures_on=matures_on)
            for name, each in RULES.items():
                scenario = next((s for s in result.scenarios if s.rules is each), None)
                if scenario is None or not scenario.models:
                    continue
                lowest = lowest_prices(loan, facts, [on + timedelta(days=1)], each, {})
                if isinstance(lowest, str):
                    continue
                share = lowest[0] / last
                (odds,) = [m.odds for m in scenario.models if m.model is SHIPS]
                for one in odds:
                    compared += 1
                    reading = read(table, name, day_for(table, one.until), share)
                    if not agrees(reading, one.probability):
                        found.append(f"{name}, {room}% room, {one.until}: not as in forecast().")
    if not compared:
        found.append("No loan could be compared with forecast().")
    return found


def agrees(reading: Reading, probability: float) -> bool:
    slack = WIDEST - (LEVELS[1] - LEVELS[0])  # for rounding, beyond the ends
    if reading.side is Side.BELOW:
        return probability <= LEVELS[0] + slack
    if reading.side is Side.ABOVE:
        return probability >= LEVELS[-1] - slack
    return reading.odds is not None and abs(reading.odds - probability) <= WIDEST


def as_table(content: object) -> dict[str, Any]:
    if not isinstance(content, dict):
        raise TableError("The saved table is not in the expected form.")
    return cast(dict[str, Any], content)
