"""Hand cases for the watch job, worked out before the code. "Today" is always passed in."""

from datetime import date, timedelta
from pathlib import Path

import pytest
from published import DAY_2, as_bytes, made_status, made_table, published

from goldloan import watch
from goldloan.cli import main

DAY = timedelta(days=1)


def look(state: Path, today: date, **files: bytes | None) -> list[str]:
    state.mkdir(exist_ok=True)
    for name, content in published().items():
        (state / name).write_bytes(content)
    for name, content in files.items():
        path = state / name.replace("_", ".")
        path.unlink() if content is None else path.write_bytes(content)
    return watch.tables(state, today)


@pytest.mark.parametrize(("age", "green"), [(0, True), (1, True), (2, True), (3, False)])
def test_hand_case_a_the_age_of_the_last_good_table(tmp_path: Path, age: int, green: bool) -> None:
    found = look(tmp_path, DAY_2 + age * DAY)
    assert (found == []) is green
    assert green or f"The last good table is from {DAY_2}, 3 days ago" in found[0]


def failed(day: date) -> bytes:
    status = made_status()
    status["last_run"] |= {"date": str(day), "result": "failed", "reason": "nbp.pl is down."}
    return as_bytes(status)


def test_hand_case_b_a_failure_today_is_the_daily_jobs_to_report(tmp_path: Path) -> None:
    today = DAY_2 + DAY
    assert look(tmp_path, today, status_json=failed(today)) == []


def test_failing_every_day_is_noticed(tmp_path: Path) -> None:
    """The last run is from today, but the last good table is not."""
    today = DAY_2 + 3 * DAY
    assert "The last good table" in look(tmp_path, today, status_json=failed(today))[0]


def test_hand_case_c_the_branch_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "empty").mkdir()
    (tmp_path / "empty" / ".git").mkdir()  # as the workflow leaves it
    for state in (tmp_path / "none", tmp_path / "empty"):
        assert watch.tables(state, DAY_2) == ["The tables branch is missing or empty."]
        assert main(["watch", "tables", "--state", str(state)]) == 1
        said = capsys.readouterr()
        assert "missing" in said.err and "Traceback" not in said.err + said.out


def test_a_status_or_table_that_cannot_be_used(tmp_path: Path) -> None:
    never = made_status()
    never["last_good"] = None
    never["last_run"] |= {"result": "failed", "reason": "why"}
    old_table = as_bytes(made_table(DAY_2 - DAY))
    assert look(tmp_path, DAY_2, status_json=None) == ["status.json is missing."]
    assert "status.json" in look(tmp_path, DAY_2, status_json=b"{broken")[0]
    assert "status.json" in look(tmp_path, DAY_2, status_json=b"\xff")[0]
    assert "never" in look(tmp_path, DAY_2, status_json=as_bytes(never))[0]
    assert look(tmp_path, DAY_2, table_json=None) == ["table.json is missing."]
    assert "not about the table" in look(tmp_path, DAY_2, table_json=old_table)[0]
    assert "after today" in look(tmp_path, DAY_2 - DAY)[0]


def test_a_quiet_main() -> None:
    last = date(2026, 12, 23)
    assert watch.main_branch(last, last) == []
    assert watch.main_branch(last, last + 44 * DAY) == []
    (found,) = watch.main_branch(last, last + 45 * DAY)
    assert "45 days" in found and "60" in found


def test_the_weekly_look_always_comes_before_day_60() -> None:
    """The first weekly run on day 45 or later is on day 51 at the latest."""
    assert watch.QUIET_AFTER + 7 < 60


def test_the_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["watch", "main", "--last-commit", "2020-01-01"]) == 1
    assert main(["watch", "main", "--last-commit", "2999-01-01"]) == 0
    look(tmp_path, DAY_2)
    # The command uses the real clock, so the limit moves instead.
    for oldest, code in ((10**6, 0), (-1, 1)):
        monkeypatch.setattr(watch, "OLDEST", oldest)
        assert main(["watch", "tables", "--state", str(tmp_path)]) == code
    assert "OK" in capsys.readouterr().out
