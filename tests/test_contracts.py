"""The contracts of the four published files. Every file here is made up."""

import dataclasses
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any, get_args

import jsonschema
import pytest
from published import (
    COMMIT,
    DAY_1,
    DAY_2,
    OUTCOMES,
    as_bytes,
    made_forecasts,
    made_status,
    made_table,
    outcome,
    published,
)

from goldloan import contracts, daily, table
from goldloan.contracts import SCHEMAS, Status, Table, problems, schema
from goldloan.forecast import HORIZONS, Settings

CONTRACTS = Path(__file__).parent.parent / "contracts"


def schema_refuses(name: str, content: Any) -> bool:
    checker = jsonschema.Draft202012Validator(
        json.loads((CONTRACTS / f"{name}.schema.json").read_text()),
        format_checker=jsonschema.FormatChecker(),
    )
    return not checker.is_valid(content)  # pyright: ignore[reportUnknownMemberType]


def test_the_made_up_files_fit() -> None:
    assert problems(published()) == []
    assert problems({**published(), "forecasts.csv": b"", "outcomes.csv": b""}) == []
    assert not schema_refuses("table", made_table())
    assert not schema_refuses("status", made_status())


@pytest.mark.parametrize("name", SCHEMAS)
def test_the_schema_files_are_those_of_the_models(name: str) -> None:
    saved = (CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8")
    assert saved == schema(SCHEMAS[name]), "Run: uv run python scripts/write_contracts.py"
    jsonschema.Draft202012Validator.check_schema(json.loads(saved))


def test_the_models_follow_the_code() -> None:
    for model in (Table, Status):
        assert get_args(model.model_fields["format"].annotation) == (table.FORMAT,)
    assert set(contracts.ModelSettings.model_fields) == {
        field.name for field in dataclasses.fields(Settings)
    }
    for model in (contracts.ValueShares, contracts.RuleLimits):
        assert list(model.model_fields) == list(table.RULES)
    assert set(contracts.KEPT) == set(Status.model_fields) - {"format"}


# Hand case f, worked out before the code: a missing field, a wrong type and an unknown format
# number are each refused, by our check and by the JSON Schema, and the message names the field.


def change(**fields: Any) -> Callable[[dict[str, Any]], None]:
    return lambda content: content.update(fields)


def drop(name: str) -> Callable[[dict[str, Any]], None]:
    return lambda content: content.pop(name)


def cut_a_level(content: dict[str, Any]) -> None:
    rows = [list(row) for row in content["limits"]["older"]]
    rows[16].pop()
    content["limits"] = {**content["limits"], "older": rows}


@pytest.mark.parametrize(
    ("edit", "named"),
    [
        (drop("forecast_date"), "forecast_date: missing"),
        (change(h10_checked="yes"), "h10_checked: bool"),
        (change(format=2), "format: literal"),
        (change(format="1"), "format: literal"),
        (change(extra=1), "extra: extra forbidden"),
        (change(**{"7391.25": 1}), "[a field]: extra forbidden"),
        (change(forecast_date="22-12-2026"), "forecast_date: date"),
        (change(average_share=0), "average_share: greater than"),
        (change(commit="main"), "commit: string pattern"),
        (change(levels=[0.5]), "levels: too short"),
        (cut_a_level, "limits.older.16: too short"),
    ],
)
def test_hand_case_f_a_table_that_does_not_fit(
    edit: Callable[[dict[str, Any]], None], named: str
) -> None:
    content = made_table()
    edit(content)
    found = problems({"table.json": as_bytes(content)})
    assert len(found) == 1 and named in found[0], found
    assert schema_refuses("table", content)


@pytest.mark.parametrize(
    ("edit", "named", "in_schema"),
    [
        (drop("last_good"), "last_good: missing", True),
        (change(format=2), "format: literal", True),
        (change(missed_weekdays=["soon"]), "missed_weekdays.0: date", True),
        (change(last_run={"date": "2026-12-22"}), "last_run.result: missing", True),
        (change(last_good=None), "the whole: value error", False),
    ],
)
def test_a_status_that_does_not_fit(
    edit: Callable[[dict[str, Any]], None], named: str, in_schema: bool
) -> None:
    content = made_status()
    edit(content)
    found = problems({"status.json": as_bytes(content)})
    assert named in found[0], found
    assert schema_refuses("status", content) is in_schema


def test_a_reason_goes_with_a_failure_only() -> None:
    for result, reason in (("failed", None), ("published", "why")):
        content = made_status()
        content["last_run"] |= {"result": result, "reason": reason}
        assert problems({"status.json": as_bytes(content)}) == [
            "status.json: last_run: value error"
        ]


def test_files_that_cannot_be_read() -> None:
    for content in (b"", b"{broken", b"[]", b"\xff\xfe", b"null"):
        assert problems({"table.json": content}), content
    assert problems({"table.json": as_bytes(made_table()).replace(b"0.97", b"NaN", 1)})
    assert problems({"forecasts.csv": b"\xff\xfe"}) == ["forecasts.csv: is not text"]
    assert problems({"other.txt": b""}) and problems({"outcomes.csv": b""})


def test_the_status_must_be_about_the_table_beside_it() -> None:
    other = as_bytes(made_status(DAY_1))
    assert "last_good" in problems({**published(), "status.json": other})[0]


def test_a_message_never_repeats_a_value() -> None:
    secret = "7391.25"
    table_, status = made_table(), made_status()
    for name in table_:
        found = problems({"table.json": as_bytes(table_ | {name: secret})})
        assert name in ("model", "credit") or found
        assert secret not in " ".join(found)
    for name in status:
        assert secret not in " ".join(problems({"status.json": as_bytes(status | {name: secret})}))
    rows = made_forecasts()
    for old in ("0.123456", "current", COMMIT, "2027-01-20"):
        found = problems({"forecasts.csv": rows.replace(old, secret, 1).encode()})
        assert found and secret not in " ".join(found)


# forecasts.csv


def lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def test_each_date_needs_every_forecast() -> None:
    """Hand case e: the last row is missing, and the checksum was made again to match."""
    whole = made_forecasts()
    count = len(table.RULES) * len(table.ROOMS) * len(HORIZONS)
    short = "".join(lines(whole)[:-1])
    assert problems({"forecasts.csv": whole.encode()}) == []
    assert problems({"forecasts.csv": short.encode()}) == [
        f"forecasts.csv: {DAY_2}: needs {count} different forecasts, and has {count - 1}"
    ]
    twice = "".join([*lines(whole)[:-1], lines(whole)[-2]])  # the right number, but one is twice
    assert "different forecasts" in problems({"forecasts.csv": twice.encode()})[0]


def test_old_dates_stay_valid_when_the_loans_change(monkeypatch: pytest.MonkeyPatch) -> None:
    old = made_forecasts(DAY_1)
    smaller = contracts.grid(table.RULES, (5, 10), HORIZONS)
    monkeypatch.setattr(contracts, "GRIDS", (*contracts.GRIDS, (DAY_2, smaller)))
    kept = [one for one in lines(made_forecasts(DAY_2))[1:] if one.split(",")[2] in ("5", "10")]
    assert problems({"forecasts.csv": (old + "".join(kept)).encode()}) == []
    assert problems({"forecasts.csv": made_forecasts().encode()})  # the new date has too many


@pytest.mark.parametrize(
    ("old", "new", "named"),
    [
        ("0.123456", "0.12", "line 2, odds"),
        ("0.123456", "1.200000", "line 2, odds"),
        ("2027-01-20", "2027-01-21", "line 2, until"),
        ("2026-12-21", "2026-13-21", "line 2, forecast_date"),
        ("forecast_date", "date", "expected form"),
        (COMMIT, "main", "line 2, commit"),
        ("\n", "\r\n", "lines do not end"),
    ],
)
def test_a_forecast_row_that_does_not_fit(old: str, new: str, named: str) -> None:
    text = made_forecasts().replace(old, new, 1)
    assert named in problems({"forecasts.csv": text.encode()})[0]


def test_dates_must_be_in_order() -> None:
    head, *rows = lines(made_forecasts())
    half = len(rows) // 2
    for wrong in ([*rows[half:], *rows[:half]], [*rows[1:], rows[0]]):
        assert "not in order" in " ".join(
            problems({"forecasts.csv": "".join([head, *wrong]).encode()})
        )


# outcomes.csv


@pytest.mark.parametrize(
    ("rows", "named"),
    [
        (outcome(DAY_1 - timedelta(days=1)), "line 2: has no forecast"),
        (outcome(days=45), "line 2: has no forecast"),
        (outcome() + outcome(result="yes"), "line 3: is there twice"),
        (outcome(result="maybe"), "line 2, outcome"),
        (outcome(result="left out"), "line 2, note"),
        (outcome().replace("2027-01-20", "2027-01-19"), "line 2, filled_on"),
    ],
)
def test_an_outcome_that_does_not_fit(rows: str, named: str) -> None:
    found = problems({**published(), "outcomes.csv": (OUTCOMES + rows).encode()})
    assert len(found) == 1 and named in found[0], found


def test_outcomes_that_fit() -> None:
    rows = outcome() + outcome(days=60, result="left out", note="why") + outcome(DAY_2)
    assert problems({**published(), "outcomes.csv": (OUTCOMES + rows).encode()}) == []


def test_the_grid_comes_from_the_code() -> None:
    assert contracts.grid_on(date(2030, 1, 1)) == contracts.grid(table.RULES, table.ROOMS, HORIZONS)
    assert daily.FILES == contracts.FILES
