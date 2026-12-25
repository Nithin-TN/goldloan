"""Runs that start late, through the real command with a set clock. Every price is made up.

On 24 December 2026 GitHub started two runs over five hours late. It was the 25th in India and
still the 24th in Warsaw, and nbp.pl refused a range ending on the 25th. The expected dates below
were worked out by hand: Warsaw is an hour ahead of UTC in winter and two hours in summer.
"""

import json
import re
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from market import Market

from goldloan import cli, contracts, daily, price_store
from goldloan.cli import main
from goldloan.forecast import FINAL
from goldloan.price_store import PriceError, publishing_day

THURSDAY = date(2026, 12, 24)
DAY = timedelta(days=1)
QUICK = replace(FINAL, paths=2_500)
REAL_JOB = daily.Job


def utc(text: str) -> datetime:
    return datetime.fromisoformat(f"{text}+00:00")


class GitHub:
    """Starts the command at a given moment and publishes what it makes, as the workflow does."""

    def __init__(self, root: Path, market: Market, patch: pytest.MonkeyPatch) -> None:
        self.root, self.market, self.patch, self.count = root, market, patch, 0
        self.state = root / "state"
        self.state.mkdir()

    def start(self, moment: str, *words: str) -> tuple[int, set[str]]:
        self.count += 1
        now = utc(moment)
        self.market.asked.clear()
        self.market.today = {"24": THURSDAY, "25": THURSDAY + DAY}[warsaw_day_by_hand(moment)]
        self.patch.setattr(price_store, "today", lambda: publishing_day(now))
        self.patch.setattr(cli.daily, "Job", self._job)
        out, data = self.root / f"out{self.count}", self.root / f"data{self.count}"
        code = main(
            ["daily", "--state", str(self.state), "--out", str(out), "--data", str(data),
             "--commit", "c" * 40, *words]
        )  # fmt: skip
        made = {path.name for path in out.iterdir()} if out.exists() else set[str]()
        for name in made:
            (self.state / name).write_bytes((out / name).read_bytes())
        return code, made

    def _job(self, *args: Any) -> daily.Job:
        job = REAL_JOB(*args)
        return replace(job, settings=QUICK, get=self.market.get, sleep=self.market.sleep)

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.state.iterdir()}

    def status(self) -> dict[str, Any]:
        return json.loads((self.state / "status.json").read_text())

    def forecast_dates(self) -> list[str]:
        lines = (self.state / "forecasts.csv").read_text().splitlines()[1:]
        return sorted({line.split(",")[0] for line in lines})


def warsaw_day_by_hand(moment: str) -> str:
    """In December the day changes at 23:00 UTC."""
    day, hour = int(moment[8:10]), int(moment[11:13])
    return str(day + (hour >= 23))


@pytest.fixture
def github(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GitHub:
    return GitHub(tmp_path, Market(THURSDAY - DAY), monkeypatch)


@pytest.mark.parametrize(
    ("moment", "day"),
    [
        ("2026-12-24T19:15", "2026-12-24"),  # case a: 00:45 on the 25th in India
        ("2026-12-24T20:52", "2026-12-24"),  # 02:22 on the 25th in India
        ("2026-12-24T22:59", "2026-12-24"),
        ("2026-12-24T23:00", "2026-12-25"),
        ("2026-12-24T23:30", "2026-12-25"),  # case b
        ("2026-07-01T21:59", "2026-07-01"),
        ("2026-07-01T22:30", "2026-07-02"),  # case c: summer time
        ("2027-03-27T22:30", "2027-03-27"),  # the night before summer time starts
        ("2027-03-28T22:30", "2027-03-29"),  # the night after
        ("2026-12-31T23:30", "2027-01-01"),
    ],
)
def test_the_day_is_warsaws(moment: str, day: str) -> None:
    assert str(publishing_day(utc(moment))) == day


def test_a_time_without_a_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="time zone"):
        publishing_day(datetime(2026, 12, 24, 19, 15))


@pytest.mark.slow
@pytest.mark.parametrize("moment", ["2026-12-24T19:15", "2026-12-24T20:52"])
def test_cases_a_and_f_a_late_run_belongs_to_its_own_day(github: GitHub, moment: str) -> None:
    github.market.add(THURSDAY)
    code, made = github.start(moment, "--retry")
    assert code == 0 and made == set(daily.FILES)
    ends = re.findall(r"/\d{4}-\d\d-\d\d/(\d{4}-\d\d-\d\d)/", " ".join(github.market.asked))
    assert len(ends) == 15 and max(ends) == "2026-12-24"
    assert github.forecast_dates() == ["2026-12-24"]
    assert github.status()["last_run"]["date"] == "2026-12-24"
    assert contracts.problems(github.files()) == []


@pytest.mark.slow
def test_case_d_an_early_try_without_a_price_does_not_block_the_next(github: GitHub) -> None:
    code, made = github.start("2026-12-24T11:27", "--retry")
    assert code == 0 and made == set(daily.FILES)  # new odds from yesterday's price
    assert (github.state / "forecasts.csv").read_text() == ""
    github.market.add(THURSDAY)
    code, made = github.start("2026-12-24T12:43", "--retry")
    assert code == 0 and made == set(daily.FILES)
    assert github.forecast_dates() == ["2026-12-24"]
    assert (github.state / "forecasts.csv").read_text().count("\n") == 25  # one forecast


@pytest.mark.slow
def test_case_e_a_late_retry_after_a_good_run_does_nothing(
    github: GitHub, capsys: pytest.CaptureFixture[str]
) -> None:
    github.market.add(THURSDAY)
    assert github.start("2026-12-24T12:43", "--retry")[0] == 0
    before = github.files()
    assert github.start("2026-12-24T20:52", "--retry") == (0, set())
    assert "Nothing to do" in capsys.readouterr().out
    assert github.files() == before and github.market.asked == []


@pytest.mark.slow
def test_after_midnight_in_warsaw_the_day_is_missed_and_never_filled_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Wednesday has a forecast, Thursday's price came out, and the only run began too late."""
    github = GitHub(tmp_path, Market(THURSDAY - DAY), monkeypatch)
    before = daily.Job(
        github.state, github.state, tmp_path / "first", Path("facts"), THURSDAY - DAY, "c" * 40,
        QUICK, github.market.get, github.market.sleep,
    )  # fmt: skip
    assert daily.run(before).good
    github.market.add(THURSDAY)
    assert github.start("2026-12-24T23:30", "--retry")[0] == 0
    assert github.forecast_dates() == ["2026-12-23"]
    assert github.status()["missed_weekdays"] == ["2026-12-24"]


def test_a_fetch_by_hand_asks_for_no_later_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[date] = []

    def fetch(_: Path, today: date, **__: Any) -> price_store.Fetched:
        asked.append(today)
        return price_store.Fetched({}, ())

    monkeypatch.setattr(price_store, "fetch", fetch)
    monkeypatch.setattr(price_store, "today", lambda: publishing_day(utc("2026-12-24T19:15")))
    assert main(["prices", "fetch", "--data", str(tmp_path)]) == 0
    assert asked == [THURSDAY]


@pytest.mark.parametrize(
    "words",
    [
        ["daily", "--state", "S", "--out", "O", "--commit", "c" * 40],
        ["watch", "tables", "--state", "S"],
        ["watch", "main", "--last-commit", "2026-12-24"],
        ["prices", "fetch"],
    ],
)
def test_without_time_zone_data_there_is_a_message_and_no_guess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    words: list[str],
) -> None:
    def missing(key: str) -> None:
        raise price_store.ZoneInfoNotFoundError(f"No time zone found with key {key}")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(price_store, "ZoneInfo", missing)
    with pytest.raises(PriceError):
        price_store.today()
    assert main(words) == 1
    assert "no time zone data" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_the_workflow_tries_three_times_and_names_warsaws_day() -> None:
    text = Path(".github/workflows/daily.yml").read_text()
    flow: dict[Any, Any] = yaml.safe_load(text)
    crons = [one["cron"] for one in flow[True]["schedule"]]  # YAML reads "on" as true
    assert crons == ["27 11 * * *", "43 12 * * *", "43 15 * * *"]
    assert "TZ=Europe/Warsaw date +%F" in text and "date -u" not in text
