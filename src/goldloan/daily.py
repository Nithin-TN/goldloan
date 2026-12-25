"""The daily job: fetch recent prices, make the table, check it, and only then let it be published.

It reads the last published files from one folder and writes the new ones to another. It never
pushes: the workflow's second job does that. If anything fails, the only new file is the status,
so the last good table stays as it is. The size of a price move is never a reason to fail.
Every file is checked against its contract first, and the status always fits its own.
"""

import json
import re
import time
import traceback
import warnings
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, cast

from goldloan import contracts, price_store, prices, record, table
from goldloan.contracts import FILES, FORECASTS, OUTCOMES, STATUS, TABLE
from goldloan.duty import DutyTable
from goldloan.facts import Fact, FactError, OverdueFactWarning, load_facts
from goldloan.forecast import FINAL, SHIPS, Settings
from goldloan.prices import Series

__all__ = ["FILES", "FORECASTS", "OUTCOMES", "STATUS", "TABLE"]  # tests and the workflow use these
# Five requests of 93 days for each series, less the 16 days that the rates start early.
FETCH_DAYS = 5 * price_store.MAX_DAYS - 16
PUBLISHED, FAILED = "published", "failed"
NO_COMMIT = "0" * 40


class DailyError(Exception):
    """Nothing may be published. The message goes in the status, so it never holds a price."""


@dataclass(frozen=True)
class Job:
    state: Path  # the last published files; empty before the first run
    out: Path  # where the new files go
    data: Path  # prices, never published
    facts: Path
    today: date  # the date in Warsaw, from price_store.publishing_day
    commit: str
    settings: Settings = FINAL
    get: Callable[[str], bytes | None] = price_store.get
    sleep: Callable[[float], None] = time.sleep


@dataclass(frozen=True)
class Result:
    good: bool
    lines: tuple[str, ...]  # safe to show in a log


def done_today(state: Path, today: date) -> bool:
    """Whether a retry has nothing to do: today's price, or a weekend's odds, are published."""
    status, _ = _read_status(state)
    run, good = status.get("last_run", {}), status.get("last_good", {})
    return (
        run.get("result") == PUBLISHED
        and run.get("date") == str(today)
        and (good.get("price_published_on") == str(today) or today.weekday() > 4)
    )


def run(job: Job) -> Result:
    """Write the new files. On any failure, write only the status, with the reason."""
    old, lost = _read_status(job.state)
    seen = _Seen(
        missed=old.get("missed_weekdays", []), overdue=old.get("facts_to_recheck", []), lost=lost
    )
    try:
        files = _make(job, seen)
        made = cast(dict[str, Any], json.loads(files[TABLE]))
        status = _status(job, seen, PUBLISHED, None) | {
            "last_good": {
                "forecast_date": made["forecast_date"],
                "price_published_on": made["price_published_on"],
                "commit": job.commit,
            }
        }
        files |= {STATUS: _json(status)}
        if wrong := contracts.problems({name: text.encode() for name, text in files.items()}):
            raise DailyError("The files do not fit their contract. " + " ".join(wrong[:3]))
    except (price_store.PriceError, table.TableError, record.RecordError, DailyError) as error:
        return _fail(job, old, seen, str(error))
    except FactError:
        return _fail(job, old, seen, "The facts failed their checks. Run: goldloan build")
    except Exception as error:
        # The message of an unexpected error could hold a price, so only its kind and place show.
        at = traceback.extract_tb(error.__traceback__)[-1]
        why = f"Unexpected {type(error).__name__} at {Path(at.filename).name}:{at.lineno}."
        return _fail(job, old, seen, why)
    _write(job.out, files)
    return Result(True, tuple(_report(files, status)))


@dataclass
class _Seen:
    """What the status should list, gathered on the way, so a failed run can list it too."""

    missed: list[str]
    overdue: list[str]
    warnings: list[str] = field(default_factory=list[str])
    lost: list[str] = field(default_factory=list[str])  # parts of the last status


def _make(job: Job, seen: _Seen) -> dict[str, str]:
    facts = _load(job, seen)
    fetched = price_store.fetch(
        job.data,
        job.today,
        since=job.today - timedelta(days=FETCH_DAYS - 1),
        get=job.get,
        sleep=job.sleep,
    )
    seen.warnings = list(fetched.warnings)
    raw = price_store.read(job.data)
    book = prices.build_book(raw, DutyTable(facts), today=job.today)
    forecasts, outcomes = _text(job.state / FORECASTS), _text(job.state / OUTCOMES)
    published = [value.on for value in raw[Series.GOLD]]
    # Added to the old list, because the prices fetched do not reach back for ever.
    missed = {str(day) for day in record.missed_days(forecasts, published, job.today)}
    seen.missed = sorted(missed | set(seen.missed))
    _check_newest(book, published)

    made = table.make(
        book,
        facts,
        job.settings,
        on=job.today,
        commit=job.commit,
        h10_checked=not fetched.warnings and bool(book.rate_differences),
    )
    # Checked as it will be read, after being turned into text and back.
    text = _table_text(made.table)
    saved = table.as_table(json.loads(text))
    if wrong := table.problems(saved) or table.disagreements(saved, book, facts, job.settings):
        raise DailyError("The table failed its check. " + " ".join(wrong[:3]))

    new_forecasts = forecasts
    if book.estimates[-1].dates.published_on == job.today:
        new_forecasts = record.add_forecast(
            forecasts,
            made.record,
            on=job.today,
            model=str(SHIPS),
            settings=job.settings,
            commit=job.commit,
        )
    new_outcomes = record.add_outcomes(new_forecasts, outcomes, book, today=job.today)
    if not (
        record.only_grew(forecasts, new_forecasts) and record.only_grew(outcomes, new_outcomes)
    ):
        raise DailyError("The accuracy record would have been changed, not only added to.")
    return {TABLE: text, FORECASTS: new_forecasts, OUTCOMES: new_outcomes}


def _load(job: Job, seen: _Seen) -> list[Fact]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", OverdueFactWarning)
        facts = load_facts(job.facts, today=job.today)
    seen.overdue = [str(w.message) for w in caught if w.category is OverdueFactWarning]
    return facts


def _check_newest(book: prices.Book, published: list[date]) -> None:
    """If the newest price cannot be used, do not quietly go on with the one before it."""
    if not published or not book.estimates:
        raise DailyError(prices.NO_PRICE)
    newest = max(published)
    if book.estimates[-1].dates.published_on < newest:
        why = " ".join(
            dict.fromkeys(f.text for f in book.flags if f.on == newest and f.series is Series.GOLD)
        )
        raise DailyError(f"The price published on {newest} cannot be used. {why}".strip())


def _status(job: Job, seen: _Seen, result: str, reason: str | None) -> dict[str, Any]:
    lost = "The last status did not fit its contract. Left out: " + ", ".join(seen.lost)
    return {
        "format": table.FORMAT,
        "last_run": {
            "date": str(job.today),
            "result": result,
            "reason": reason,
            "warnings": seen.warnings + ([lost] if seen.lost else []),
            "commit": job.commit,
        },
        "last_good": None,
        "missed_weekdays": seen.missed,
        "facts_to_recheck": seen.overdue,
    }


def _fail(job: Job, old: dict[str, Any], seen: _Seen, reason: str) -> Result:
    status = _status(job, seen, FAILED, reason) | {"last_good": old.get("last_good")}
    if wrong := _status_faults(status):
        reason = (
            f"The status did not fit its contract, so this is a short one. {wrong[0]}. {reason}"
        )
        status = _short_status(job, old, status, reason)
    _write(job.out, {STATUS: _json(status)})
    return Result(False, ("NOTHING PUBLISHED. The last good table is unchanged.", reason))


def _status_faults(status: dict[str, Any]) -> list[str]:
    try:
        return contracts.problems({STATUS: _json(status).encode()})
    except (TypeError, ValueError):
        return [f"{STATUS}: cannot be written as JSON"]


def _short_status(
    job: Job, old: Mapping[str, Any], status: Mapping[str, Any], reason: str
) -> dict[str, Any]:
    """One that always fits, so a failure is never hidden behind yesterday's status."""
    commit = job.commit if re.fullmatch(r"[0-9a-f]{40}", job.commit) else NO_COMMIT
    kept = contracts.usable_parts(old) | contracts.usable_parts(status)
    kept.pop("last_run", None)
    short: dict[str, Any] = {
        "format": table.FORMAT,
        "last_run": {
            "date": str(job.today),
            "result": FAILED,
            "reason": reason,
            "warnings": [],
            "commit": commit,
        },
        "last_good": None,
        "missed_weekdays": [],
        "facts_to_recheck": [],
    }
    return short | kept


def _report(files: dict[str, str], status: dict[str, Any]) -> list[str]:
    good, last = status["last_good"], status["last_run"]
    return [
        f"READY. Forecast of {good['forecast_date']}, with the price published on"
        f" {good['price_published_on']}.",
        f"Table: {len(files[TABLE].encode()):,} bytes. Checks passed.",
        f"Record: {max(files[FORECASTS].count(chr(10)) - 1, 0)} forecasts,"
        f" {max(files[OUTCOMES].count(chr(10)) - 1, 0)} outcomes.",
        *(f"warning: {text}" for text in last["warnings"]),
        *(f"missed: {day}" for day in status["missed_weekdays"]),
        *(f"facts: {text}" for text in status["facts_to_recheck"]),
    ]


def _read_status(state: Path) -> tuple[dict[str, Any], list[str]]:
    """The usable parts of the old status, and the names of the others.

    A broken one must not stop the job: a missed day is never filled in.
    """
    if not (state / STATUS).exists():
        return {}, []
    try:
        content: object = json.loads(_text(state / STATUS))
    except ValueError:
        content = {}
    kept = contracts.usable_parts(
        cast(dict[str, Any], content) if isinstance(content, dict) else {}
    )
    return kept, [name for name in contracts.KEPT if name not in kept]


def _text(path: Path) -> str:
    return path.read_bytes().decode() if path.exists() else ""


def _write(out: Path, files: dict[str, str]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_bytes(text.encode())


def _json(content: dict[str, Any]) -> str:
    return json.dumps(content, indent=1, ensure_ascii=False, allow_nan=False) + "\n"


def _table_text(made: dict[str, Any]) -> str:
    """One line for each day, so the file stays readable and small."""

    def compact(content: object) -> str:
        return json.dumps(content, separators=(",", ":"), allow_nan=False)

    limits = ",\n".join(
        f'"{name}": [\n' + ",\n".join(compact(day) for day in days) + "\n]"
        for name, days in made["limits"].items()
    )
    short = made | {"levels": "@levels", "limits": "@limits"}
    text = _json(short).replace('"@levels"', compact(made["levels"]))
    return text.replace('"@limits"', "{\n" + limits + "\n}")
