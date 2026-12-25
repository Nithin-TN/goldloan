"""Fetches raw prices and keeps them in data/, as one Parquet file read through DuckDB.

Only raw values are kept, each with its source, the day it was fetched and a hash of the
response it came in. Estimates are worked out when read. A fetch that fails changes nothing.
"""

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import duckdb

from goldloan.prices import SENSIBLE, Series, Value

FILE = "prices.parquet"
MAX_DAYS = 93  # NBP's limit for one request
PAUSE = 2.0  # seconds before each request; NBP may treat heavy use as an attack
TRIES = 3

_NBP = "https://api.nbp.pl/api"
_H10 = "https://www.federalreserve.gov/releases/h10/hist/dat00_in.htm"
_NBP_ZONE = "Europe/Warsaw"
_USER_AGENT = "price-fetch/0.1"
_PLACES = 8
# The rates start earlier, so the first gold price has one from the day before.
_START = {
    Series.GOLD: date(2013, 1, 2),
    Series.RUPEE: date(2012, 12, 17),
    Series.DOLLAR: date(2012, 12, 17),
    Series.H10: date(2012, 12, 17),
}
_PATH = {
    Series.GOLD: "cenyzlota",
    Series.RUPEE: "exchangerates/rates/a/inr",
    Series.DOLLAR: "exchangerates/rates/a/usd",
}


class PriceError(Exception):
    """Prices could not be fetched or read. The message is shown to the user."""


@dataclass(frozen=True)
class Row:
    series: Series
    value: Value
    source: str
    fetched_on: date
    response_hash: str


@dataclass(frozen=True)
class Fetched:
    added: dict[Series, int]
    warnings: tuple[str, ...]


def publishing_day(now: datetime) -> date:
    """The date in Warsaw, where nbp.pl publishes. It refuses a request for a later day.

    India's date is ahead of it for some hours each night, and GitHub can start a run hours late.
    """
    if now.tzinfo is None:
        raise ValueError("now must have a time zone")
    try:
        return now.astimezone(ZoneInfo(_NBP_ZONE)).date()
    except (ZoneInfoNotFoundError, OSError) as error:
        raise PriceError(
            "This computer has no time zone data, so the date in Warsaw is not known and nothing"
            " was done. On Windows, run: uv sync. Elsewhere, install the system's tzdata package."
        ) from error


def today() -> date:
    return publishing_day(datetime.now(UTC))


def get(url: str) -> bytes | None:
    """The body of a page, or None if the server has nothing there (404)."""
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def fetch(
    directory: Path,
    today: date,
    *,
    until: date | None = None,
    since: date | None = None,
    get: Callable[[str], bytes | None] = get,
    sleep: Callable[[float], None] = time.sleep,
) -> Fetched:
    """Fetch the days we do not have yet, and save them all at once.

    today is the date in Warsaw, from publishing_day: nbp.pl refuses a day that has not started.
    until leaves out every later day in every series: publication days for gold, rate days for
    the currencies and H.10. A later fetch without it carries on from there.
    since starts an empty store later than the full history. The rates then start a little earlier
    than gold, so that the first gold price has one from the day before.
    H.10 is only a check, so its failure is a warning. Any NBP failure raises PriceError and
    leaves the stored file as it was.
    """
    end = min(until, today) if until else today
    stored = read_rows(directory)
    new: list[Row] = []
    warnings: list[str] = []
    for series in Series:
        last = max((row.value.on for row in stored if row.series is series), default=None)
        start = last + timedelta(days=1) if last else _first_day(series, since)
        if start > end:
            continue
        try:
            if series is Series.H10:
                rows = _fetch_h10(start, end, today, get, sleep)
            else:
                rows = _fetch_nbp(series, start, end, today, get, sleep)
            _check_range(series, rows)
        except PriceError as error:
            if series is not Series.H10:
                raise
            warnings.append(f"The exchange rate check was not updated. {error}")
        else:
            new += rows
    if new:
        _write(directory, stored + new)
    return Fetched({s: sum(row.series is s for row in new) for s in Series}, tuple(warnings))


def _first_day(series: Series, since: date | None) -> date:
    if since is None:
        return _START[series]
    early = _START[Series.GOLD] - _START[series]
    return max(_START[series], since - early)


def read(directory: Path) -> dict[Series, list[Value]]:
    """The raw values, by series. Empty if nothing has been fetched."""
    values: dict[Series, list[Value]] = {series: [] for series in Series}
    for row in read_rows(directory):
        values[row.series].append(replace(row.value, obtained_on=row.fetched_on))
    return values


def read_rows(directory: Path) -> list[Row]:
    path = directory / FILE
    if not path.exists():
        return []
    try:
        with duckdb.connect() as db:
            found = db.execute(
                "SELECT series, day, amount, source, fetched_on, response_hash"
                " FROM read_parquet(?) ORDER BY series, day, amount",
                [str(path)],
            ).fetchall()
        return [Row(Series(s), Value(on, v), src, got, h) for s, on, v, src, got, h in found]
    except (duckdb.Error, ValueError) as error:
        raise PriceError(f"{path} cannot be read. Move it away and fetch again.") from error


def _write(directory: Path, rows: list[Row]) -> None:
    """Replace the file only once the new one is complete."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / FILE
    draft = path.with_name("prices.tmp.parquet")
    columns = (
        [str(row.series) for row in rows],
        [row.value.on for row in rows],
        [str(row.value.amount) for row in rows],
        [row.source for row in rows],
        [row.fetched_on for row in rows],
        [row.response_hash for row in rows],
    )
    try:
        with duckdb.connect() as db:
            db.execute(
                "CREATE TABLE prices (series VARCHAR, day DATE, amount DECIMAL(18, 8),"
                " source VARCHAR, fetched_on DATE, response_hash VARCHAR)"
            )
            db.execute(
                "INSERT INTO prices SELECT unnest(?::VARCHAR[]), unnest(?::DATE[]),"
                " unnest(?::VARCHAR[])::DECIMAL(18, 8), unnest(?::VARCHAR[]), unnest(?::DATE[]),"
                " unnest(?::VARCHAR[])",
                columns,
            )
            db.table("prices").write_parquet(str(draft))
        os.replace(draft, path)
    except (duckdb.Error, OSError) as error:
        raise PriceError(
            f"The prices could not be saved to {path} ({type(error).__name__})."
        ) from error
    finally:
        draft.unlink(missing_ok=True)


# Fetching


def _try(
    url: str, get: Callable[[str], bytes | None], sleep: Callable[[float], None]
) -> bytes | None:
    problem = ""
    for attempt in range(TRIES):
        sleep(PAUSE * 4**attempt)
        try:
            return get(url)
        except urllib.error.HTTPError as error:
            problem = f"it answered {error.code}"
            if error.code < 500:
                break  # a refusal, or 429 for too many requests: asking again makes it worse
        except OSError as error:
            problem = str(error)
    raise PriceError(f"{url} could not be opened: {problem}.")


def _fetch_nbp(
    series: Series,
    start: date,
    end: date,
    today: date,
    get: Callable[[str], bytes | None],
    sleep: Callable[[float], None],
) -> list[Row]:
    rows: list[Row] = []
    for first, last in windows(start, end):
        url = f"{_NBP}/{_PATH[series]}/{first}/{last}/?format=json"
        body = _try(url, get, sleep)
        if body is None:
            continue  # nothing published in these days, such as a weekend
        digest = hashlib.sha256(body).hexdigest()
        for value in parse_nbp(series, body):
            if not first <= value.on <= last:
                raise PriceError(
                    f"nbp.pl sent a {series} value for {value.on}, which was not asked for."
                )
            rows.append(Row(series, value, "nbp.pl", today, digest))
    return rows


def windows(start: date, end: date) -> Iterator[tuple[date, date]]:
    """The days from start to end, in pieces that NBP accepts."""
    while start <= end:
        last = min(start + timedelta(days=MAX_DAYS - 1), end)
        yield start, last
        start = last + timedelta(days=1)


def parse_nbp(series: Series, body: bytes) -> list[Value]:
    day, amount = ("data", "cena") if series is Series.GOLD else ("effectiveDate", "mid")
    try:
        content: object = json.loads(body, parse_float=Decimal, parse_int=Decimal)
        if series is not Series.GOLD:
            content = cast(dict[str, object], content)["rates"]
        return [
            Value(date.fromisoformat(str(entry[day])), _number(entry[amount]))
            for entry in cast(list[dict[str, object]], content)
        ]
    except (ValueError, KeyError, TypeError, InvalidOperation) as error:
        raise PriceError(f"nbp.pl's answer for {series} is not in the expected form.") from error


def _number(value: object) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite() or abs(value) >= 10**9:
        raise ValueError("not a usable number")
    if value != round(value, _PLACES):
        raise ValueError("too many decimal places")
    return value


class _Cells(HTMLParser):
    """The text of each table cell."""

    def __init__(self) -> None:
        super().__init__()
        self.cells: list[str] = []
        self._inside = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in ("td", "th"):
            self.cells.append("")
            self._inside = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th"):
            self._inside = False

    def handle_data(self, data: str) -> None:
        if self._inside:
            self.cells[-1] += data


def _fetch_h10(
    start: date,
    end: date,
    today: date,
    get: Callable[[str], bytes | None],
    sleep: Callable[[float], None],
) -> list[Row]:
    body = _try(_H10, get, sleep)
    if body is None:
        raise PriceError(f"{_H10} was not found.")
    digest = hashlib.sha256(body).hexdigest()
    return [
        Row(Series.H10, value, "Federal Reserve H.10", today, digest)
        for value in parse_h10(body)
        if start <= value.on <= end
    ]


def parse_h10(body: bytes) -> list[Value]:
    """Rupees per dollar, by day. ND means no data, so the day is left out."""
    page = body.decode("utf-8", errors="replace")
    if "Rates in Indian rupees per U.S. dollar" not in page:
        raise PriceError("The H.10 page is not in the expected form.")
    parser = _Cells()
    parser.feed(page)
    cells = [cell.strip() for cell in parser.cells]
    values: list[Value] = []
    for day, rate in pairwise(cells):
        if re.fullmatch(r"\d{1,2}-[A-Z]{3}-\d{2}", day) and rate != "ND":
            try:
                on = datetime.strptime(day, "%d-%b-%y").date()
                values.append(Value(on, _number(Decimal(rate))))
            except (ValueError, InvalidOperation) as error:
                raise PriceError(f"The H.10 rate for {day} cannot be read.") from error
    if not values:
        raise PriceError("The H.10 page has no rates.")
    return values


def _check_range(series: Series, rows: list[Row]) -> None:
    """If most values are outside the sensible range, the unit is wrong. Convert nothing."""
    if not rows:
        return
    low, high = SENSIBLE[series]
    if not low <= median(row.value.amount for row in rows) <= high:
        raise PriceError(
            f"Most of the new {series} values are outside {low} to {high}. The unit may have"
            " changed. Nothing was saved."
        )
