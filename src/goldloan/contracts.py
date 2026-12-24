"""What the four published files must look like. The website is built from this.

Pure: no files, network or clock. docs/contracts.md explains it in words. The JSON Schemas in
contracts/ are generated from the models here by scripts/write_contracts.py.

A message names the field and the kind of fault. It never repeats a value.
"""

import json
import re
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from goldloan.record import (
    FORECAST_COLUMNS,
    LEFT_OUT,
    OUTCOME_COLUMNS,
    PLACES,
    RecordError,
    read_rows,
)
from goldloan.table import DAYS, FORMAT, HORIZONS, LEVELS, ROOMS, RULES

TABLE, STATUS = "table.json", "status.json"
FORECASTS, OUTCOMES = "forecasts.csv", "outcomes.csv"
FILES = (TABLE, STATUS, FORECASTS, OUTCOMES)
MOST = 3  # faults listed for each file

type Row = tuple[str, str, str]  # rules, room, days


def grid(rules: Any, rooms: Any, periods: Any) -> frozenset[Row]:
    return frozenset((str(r), str(n), str(d)) for r in rules for n in rooms for d in periods)


# The forecasts that each date must have, by the first date they apply to. If the rules, rooms or
# periods ever change: write out the old ones here by hand, and add the new ones from that date on.
GRIDS: tuple[tuple[date, frozenset[Row]], ...] = ((date.min, grid(RULES, ROOMS, HORIZONS)),)


def grid_on(day: date) -> frozenset[Row]:
    return next(rows for first, rows in reversed(GRIDS) if first <= day)


# The two JSON files


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


Commit = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
Text = Annotated[str, Field(min_length=1)]
Share = Annotated[float, Field(gt=0, description="A share of the last close, never a price")]
Level = Annotated[float, Field(gt=0, lt=1)]
Limits = Annotated[
    list[Annotated[list[Share], Field(min_length=len(LEVELS), max_length=len(LEVELS))]],
    Field(min_length=DAYS, max_length=DAYS, description="limits[day - 1][level]"),
]


class ModelSettings(_Strict):
    volatility_moves: Annotated[int, Field(gt=0)] | None
    decay: Annotated[float, Field(gt=0, lt=1)]
    close_share: Annotated[float, Field(gt=0, le=1)]
    paths: Annotated[int, Field(gt=0)]
    seed: Annotated[int, Field(ge=0)]
    min_moves_a: Annotated[int, Field(gt=0)]
    min_separate_b: Annotated[int, Field(gt=0)]
    min_moves_c: Annotated[int, Field(gt=0)]


class ValueShares(_Strict):
    current: Share
    older: Share


class RuleLimits(_Strict):
    current: Limits
    older: Limits


class Table(_Strict):
    format: Literal[1]
    forecast_date: date
    price_published_on: date
    last_close_date: date
    prices_old_after: date
    no_odds_after: date
    h10_checked: bool
    model: Text
    settings: ModelSettings
    commit: Commit
    closes_in_average: Annotated[int, Field(gt=0)]
    average_share: Share
    value_share: ValueShares
    tolerance: Annotated[float, Field(gt=0, lt=0.001)]
    credit: Text
    notes: Annotated[list[Text], Field(min_length=1)]
    how_to_read: Annotated[list[Text], Field(min_length=1)]
    levels: Annotated[list[Level], Field(min_length=len(LEVELS), max_length=len(LEVELS))]
    limits: RuleLimits


class LastRun(_Strict):
    date: date
    result: Literal["published", "failed"]
    reason: Text | None
    warnings: list[Text]
    commit: Annotated[Commit, Field(description="The code that ran. All zeros: not known")]

    @model_validator(mode="after")
    def _reason_only_after_a_failure(self) -> Self:
        if (self.result == "failed") is (self.reason is None):
            raise ValueError
        return self


class LastGood(_Strict):
    forecast_date: date
    price_published_on: date
    commit: Commit


class Status(_Strict):
    format: Literal[1]
    last_run: LastRun
    last_good: LastGood | None
    missed_weekdays: list[date]
    facts_to_recheck: list[Text]

    @model_validator(mode="after")
    def _a_good_run_leaves_a_good_table(self) -> Self:
        if self.last_run.result == "published" and self.last_good is None:
            raise ValueError
        return self


def schema(model: type[BaseModel]) -> str:
    """The JSON Schema as text, for contracts/."""
    made = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "x-format": FORMAT,
        **model.model_json_schema(),
    }
    return json.dumps(made, indent=1, ensure_ascii=False) + "\n"


SCHEMAS: Mapping[str, type[BaseModel]] = {"table": Table, "status": Status}

# What a later run takes over from the last status
KEPT: Mapping[str, TypeAdapter[Any]] = {
    "last_run": TypeAdapter(LastRun),
    "last_good": TypeAdapter(LastGood | None),
    "missed_weekdays": TypeAdapter(list[date]),
    "facts_to_recheck": TypeAdapter(list[Text]),
}


def usable_parts(status: Mapping[str, Any]) -> dict[str, Any]:
    """The parts of a status that fit, so that one broken part never costs the others."""
    kept: dict[str, Any] = {}
    for name, part in KEPT.items():
        if name in status:
            try:
                part.validate_json(json.dumps(status[name]), strict=True)
            except (TypeError, ValueError):  # pydantic's own error is a ValueError
                continue
            kept[name] = status[name]
    return kept


# The two CSV files


def _real_day(text: str) -> str:
    date.fromisoformat(text)
    return text


def _settings(text: str) -> str:
    """Old rows keep the settings of their day, so only the form is checked."""
    if not isinstance(json.loads(text), dict):
        raise ValueError
    return text


Day = Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\d$"), AfterValidator(_real_day)]
Count = Annotated[str, Field(pattern=r"^[1-9]\d*$")]
Odds = Annotated[str, Field(pattern=rf"^(0\.\d{{{PLACES}}}|1\.0{{{PLACES}}})$")]


class ForecastRow(_Strict):
    forecast_date: Day
    rules: Text
    room: Count
    days: Count
    until: Day
    odds: Odds
    model: Text
    settings: Annotated[str, AfterValidator(_settings)]
    commit: Commit


class OutcomeRow(_Strict):
    forecast_date: Day
    rules: Text
    room: Count
    days: Count
    outcome: Literal["yes", "no", "left out"]
    note: str
    filled_on: Day


def _end(row: ForecastRow | OutcomeRow) -> str:
    return str(date.fromisoformat(row.forecast_date) + timedelta(days=int(row.days)))


def _rows[R: BaseModel](text: str, columns: tuple[str, ...], kind: type[R]) -> list[R]:
    if "\r" in text:
        raise RecordError("The lines do not end as they should.")
    found: list[R] = []
    for number, row in enumerate(read_rows(text, columns), start=2):
        try:
            found.append(kind.model_validate(row))
        except ValidationError as error:
            raise RecordError(f"line {number}, {_named(error)[0]}") from None
    return found


def _forecast_faults(text: str) -> list[str]:
    rows = _rows(text, FORECAST_COLUMNS, ForecastRow)
    by_day: dict[str, list[Row]] = {}
    for number, row in enumerate(rows, start=2):
        if row.until != _end(row):
            return [f"line {number}, until: is not the end of the period"]
        by_day.setdefault(row.forecast_date, []).append((row.rules, row.room, row.days))
    found: list[str] = []
    if list(by_day) != sorted(by_day) or [r.forecast_date for r in rows] != [
        day for day, group in by_day.items() for _ in group
    ]:
        found.append("the dates are not in order")
    for day, group in by_day.items():
        needed = grid_on(date.fromisoformat(day))
        if sorted(group) != sorted(needed):
            found.append(f"{day}: needs {len(needed)} different forecasts, and has {len(group)}")
    return found


def _outcome_faults(text: str, forecasts: str) -> list[str]:
    known = {
        (r.forecast_date, r.rules, r.room, r.days)
        for r in _rows(forecasts, FORECAST_COLUMNS, ForecastRow)
    }
    seen: set[tuple[str, str, str, str]] = set()
    found: list[str] = []
    for number, row in enumerate(_rows(text, OUTCOME_COLUMNS, OutcomeRow), start=2):
        key = (row.forecast_date, row.rules, row.room, row.days)
        if key not in known:
            found.append(f"line {number}: has no forecast")
        if key in seen:
            found.append(f"line {number}: is there twice")
        if row.filled_on < _end(row):
            found.append(f"line {number}, filled_on: is before the period ended")
        if row.outcome == LEFT_OUT and not row.note:
            found.append(f"line {number}, note: must say why it was left out")
        seen.add(key)
    return found


# Checking


def problems(files: Mapping[str, bytes]) -> list[str]:
    """What does not fit, for the files given. The outcomes need the forecasts beside them."""

    def text(name: str) -> str:
        return files[name].decode()

    checks: dict[str, Callable[[], list[str]]] = {
        TABLE: lambda: _json_faults(Table, files[TABLE]),
        STATUS: lambda: _json_faults(Status, files[STATUS]),
        FORECASTS: lambda: _forecast_faults(text(FORECASTS)),
        OUTCOMES: lambda: _outcome_faults(text(OUTCOMES), text(FORECASTS)),
    }
    found: list[str] = []
    for name in files:
        try:
            faults = checks[name]()
        except KeyError:
            faults = ["is not one of the four files, or the forecasts are missing"]
        except UnicodeDecodeError:
            faults = ["is not text"]
        except RecordError as error:
            faults = [str(error)]
        found += [f"{name}: {fault}" for fault in faults[:MOST]]
    if not found and TABLE in files and STATUS in files:
        found += _disagreement(files)
    return found


def _disagreement(files: Mapping[str, bytes]) -> list[str]:
    table = Table.model_validate_json(files[TABLE])
    good = Status.model_validate_json(files[STATUS]).last_good
    same = good is not None and (good.forecast_date, good.price_published_on, good.commit) == (
        table.forecast_date,
        table.price_published_on,
        table.commit,
    )
    return [] if same else [f"{STATUS}, last_good: is not about the table beside it"]


def _json_faults(model: type[BaseModel], content: bytes) -> list[str]:
    try:
        model.model_validate_json(content)
    except ValidationError as error:
        return _named(error)
    return []


def _named(error: ValidationError) -> list[str]:
    """Where and what kind, without pydantic's message, which can hold the value."""
    return [
        f"{'.'.join(_safe(part) for part in fault['loc']) or 'the whole'}:"
        f" {fault['type'].replace('_', ' ')}"
        for fault in error.errors(include_url=False, include_context=False, include_input=False)
    ]


def _safe(part: int | str) -> str:
    # The name of an unknown field comes from the file, so it is shown only if it looks like one.
    plain = isinstance(part, int) or re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]{0,40}", part)
    return str(part) if plain else "[a field]"
