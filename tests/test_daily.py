"""The daily job, from fetching to the files it would publish. Every price is made up."""

import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from loans import FACTS
from market import WEDNESDAY, Market

from goldloan import cli, contracts, daily, price_store, table
from goldloan.cli import main
from goldloan.duty import DutyTable
from goldloan.forecast import FINAL
from goldloan.prices import Series, build_book
from goldloan.table import NOT_CHECKED_NOTE

pytestmark = pytest.mark.slow  # each test runs whole days of the job

QUICK = replace(FINAL, paths=2_500)
DAY = timedelta(days=1)
COMMIT = "b" * 40
ALL = set(daily.FILES)


class Days:
    """Runs the job as the workflow does: a fresh machine each time, then publishes its files."""

    def __init__(self, root: Path) -> None:
        self.root, self.state, self.count = root, root / "state", 0
        self.data = root
        self.state.mkdir()

    def run(self, market: Market, today: date, **changes: Any) -> tuple[daily.Result, set[str]]:
        self.count += 1
        out, self.data = self.root / f"out{self.count}", self.root / f"data{self.count}"
        fields: dict[str, Any] = {
            "state": self.state, "out": out, "data": self.data, "facts": Path("facts"),
            "today": today, "commit": COMMIT, "settings": QUICK,
            "get": market.get, "sleep": market.sleep,
        }  # fmt: skip
        result = daily.run(daily.Job(**(fields | changes)))
        files = {path.name for path in out.iterdir()}
        for name in files:
            (self.state / name).write_bytes((out / name).read_bytes())
        return result, files

    def bytes(self, name: str) -> bytes:
        return (self.state / name).read_bytes()

    def json(self, name: str) -> dict[str, Any]:
        return json.loads(self.bytes(name))

    @property
    def reason(self) -> str:
        return self.json("status.json")["last_run"]["reason"]


@pytest.fixture
def days(tmp_path: Path) -> Days:
    return Days(tmp_path)


def test_a_good_day(days: Days) -> None:
    market = Market()
    result, files = days.run(market, WEDNESDAY)
    assert result.good and files == ALL, result
    assert days.json("table.json")["price_published_on"] == str(WEDNESDAY)
    assert days.bytes("forecasts.csv").count(b"\n") == 25
    status = days.json("status.json")
    assert status["last_run"]["result"] == "published" and status["last_run"]["reason"] is None
    assert status["last_good"]["forecast_date"] == str(WEDNESDAY)
    assert len(market.asked) == 16 and market.waits == [2.0] * 16
    oldest = min(re.findall(r"/(\d{4}-\d\d-\d\d)/", " ".join(market.asked)))
    assert date.fromisoformat(oldest) == WEDNESDAY - timedelta(days=464)


def test_the_short_fetch_gives_the_same_odds_as_the_full_history(tmp_path: Path) -> None:
    market = Market(days=1500)
    found: list[Any] = []
    for name, since in (("full", None), ("short", WEDNESDAY - timedelta(daily.FETCH_DAYS - 1))):
        where = tmp_path / name
        price_store.fetch(where, WEDNESDAY, since=since, get=market.get, sleep=market.sleep)
        book = build_book(price_store.read(where), DutyTable(FACTS), today=WEDNESDAY)
        made = table.make(book, FACTS, QUICK, on=WEDNESDAY, commit=COMMIT, h10_checked=True)
        found.append((len(book.estimates), made))
    (full, one), (short, other) = found
    assert full > 900 and 300 < short < 325
    assert one == other


# Failures: nothing is published, and the last good files stay as they were


def check_failure(days: Days, market: Market, today: date, reason: str, **changes: Any) -> None:
    before = {name: days.bytes(name) for name in ALL}
    result, files = days.run(market, today, **changes)
    assert not result.good and files == {"status.json"}
    for name in ALL - {"status.json"}:
        assert days.bytes(name) == before[name], name
    assert re.search(reason, days.reason), days.reason
    status = days.json("status.json")
    assert status["last_run"]["result"] == "failed"
    assert status["last_good"] == json.loads(before["status.json"])["last_good"]


def nbp_down(market: Market) -> None:
    market.down = ("nbp",)


def refused(market: Market) -> None:
    market.code = 403


def not_json(market: Market) -> None:
    market.garbage = b"<html>Pardon Our Interruption</html>"


def set_newest(series: Series, amount: str) -> Callable[[Market], None]:
    def change(market: Market) -> None:
        on = max(market.values[Series.GOLD])
        if series is not Series.GOLD:
            on = sorted(market.values[Series.GOLD])[-2]  # the rate of the day before
        market.values[series][on] = Decimal(amount)

    return change


def rate_missing(market: Market) -> None:
    market.drop(sorted(market.values[Series.GOLD])[-2], Series.RUPEE)


def nothing_there(market: Market) -> None:
    for series in (Series.GOLD, Series.RUPEE, Series.DOLLAR):
        market.values[series].clear()


@pytest.mark.parametrize(
    ("spoil", "reason"),
    [
        (nbp_down, "could not be opened"),
        (refused, "it answered 403"),
        (not_json, "not in the expected form"),
        (nothing_there, "No price yet"),
        (set_newest(Series.GOLD, "-3"), f"published on {WEDNESDAY + DAY} cannot be used"),
        (set_newest(Series.GOLD, "31000"), "cannot be used"),  # an ounce, not a gram
        (set_newest(Series.RUPEE, "0.0453"), "cannot be used.*data error"),
        (rate_missing, "cannot be used.*No usable rupee rate"),
    ],
)
def test_hand_case_c_a_failed_second_day(
    days: Days, spoil: Callable[[Market], None], reason: str
) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    market.add(WEDNESDAY + DAY)
    spoil(market)
    check_failure(days, market, WEDNESDAY + DAY, reason)
    if spoil is refused:
        assert sum("nbp" in url for url in market.asked[16:]) == 1  # it does not ask again


def test_a_table_that_fails_its_check_is_never_published(
    days: Days, monkeypatch: pytest.MonkeyPatch
) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    market.add(WEDNESDAY + DAY)
    real = table.limit_shares
    monkeypatch.setattr(table, "limit_shares", lambda *a: real(*a)[::-1])  # pyright: ignore
    check_failure(days, market, WEDNESDAY + DAY, "failed its check.*fall with more days")
    monkeypatch.setattr(table, "limit_shares", lambda *a: real(*a) * 0.97)  # pyright: ignore
    check_failure(days, market, WEDNESDAY + DAY, r"failed its check.*not as in forecast\(\)")


def test_the_average_is_not_mistaken_for_the_last_close(
    days: Days, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hand case a, end to end: the average is far below the last close."""
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    market.add(WEDNESDAY + DAY, move=0.10)
    monkeypatch.setattr(table, "value_of", lambda closes, rules: float(closes[-1]))  # pyright: ignore
    check_failure(days, market, WEDNESDAY + DAY, "does not follow the rules")


def test_a_changed_record_is_never_published(days: Days, monkeypatch: pytest.MonkeyPatch) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    market.add(WEDNESDAY + DAY)
    monkeypatch.setattr(daily.record, "add_forecast", lambda *_, **__: "new\n")  # pyright: ignore
    monkeypatch.setattr(daily.record, "add_outcomes", lambda *_, **__: "new\n")  # pyright: ignore
    check_failure(days, market, WEDNESDAY + DAY, "record would have been changed")


def test_a_broken_record_and_broken_facts(days: Days, tmp_path: Path) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    check_failure(days, market, WEDNESDAY, "facts failed", facts=tmp_path / "none")
    (days.state / "forecasts.csv").write_text("broken\n")
    check_failure(days, market, WEDNESDAY, "not in the expected form")


def test_prices_that_are_too_old(days: Days) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    assert days.run(market, WEDNESDAY + 7 * DAY)[0].good
    assert any("Prices are old" in n for n in days.json("table.json")["notes"])
    check_failure(days, market, WEDNESDAY + 8 * DAY, "too old for odds")


def test_the_first_run_can_fail(days: Days) -> None:
    market = Market()
    market.down = ("nbp",)
    result, files = days.run(market, WEDNESDAY)
    assert not result.good and files == {"status.json"}
    assert days.json("status.json")["last_good"] is None


# Not failures


def test_a_weekend_updates_the_odds_and_keeps_the_prices_date(days: Days) -> None:
    friday = WEDNESDAY + 2 * DAY
    market = Market(friday)
    assert days.run(market, friday)[0].good
    record = days.bytes("forecasts.csv")
    result, files = days.run(market, friday + DAY)
    assert result.good and files == ALL
    found = days.json("table.json")
    assert found["forecast_date"] == str(friday + DAY)
    assert found["price_published_on"] == str(friday)
    assert days.bytes("forecasts.csv") == record  # only days with a new price are recorded
    assert days.json("status.json")["missed_weekdays"] == []


@pytest.mark.parametrize("size", [-0.09, -0.35])
def test_a_large_real_fall_is_published(days: Days, size: float) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    calm = days.json("table.json")
    market.add(WEDNESDAY + DAY, move=size)
    result, files = days.run(market, WEDNESDAY + DAY)
    assert result.good and files == ALL, result
    found = days.json("table.json")
    assert found["price_published_on"] == str(WEDNESDAY + DAY)
    assert found["average_share"] > calm["average_share"] * (1 - size * 0.9)


def test_h10_down_or_disputed_is_published_with_a_note(days: Days) -> None:
    market = Market()
    market.down = ("federalreserve",)
    assert days.run(market, WEDNESDAY)[0].good
    found = days.json("table.json")
    assert found["h10_checked"] is False and NOT_CHECKED_NOTE in found["notes"]
    assert "was not updated" in days.json("status.json")["last_run"]["warnings"][0]

    disputed = Market(WEDNESDAY - DAY)
    disputed.add(WEDNESDAY, gap=2)
    disputed.add(WEDNESDAY + DAY)
    assert days.run(disputed, WEDNESDAY + DAY)[0].good
    found = days.json("table.json")
    assert found["h10_checked"] is True
    assert any("rupee rate is disputed on 1 of" in note for note in found["notes"])


# The record, day by day


def test_a_second_run_on_a_day_keeps_the_first_forecast(days: Days) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    first = days.bytes("forecasts.csv")
    market.values[Series.GOLD][WEDNESDAY] *= Decimal("0.95")  # nbp.pl corrects its price
    assert days.run(market, WEDNESDAY)[0].good
    assert days.bytes("forecasts.csv") == first


def test_a_missed_day_is_listed_and_never_filled(days: Days) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    market.add(WEDNESDAY + DAY)
    market.add(WEDNESDAY + 2 * DAY)
    result, _ = days.run(market, WEDNESDAY + 2 * DAY)
    assert days.json("status.json")["missed_weekdays"] == [str(WEDNESDAY + DAY)]
    assert f"missed: {WEDNESDAY + DAY}" in result.lines
    assert str(WEDNESDAY + DAY).encode() + b",current" not in days.bytes("forecasts.csv")


def test_an_outcome_arrives_after_the_period(days: Days) -> None:
    market = Market()
    assert days.run(market, WEDNESDAY)[0].good
    for n in range(1, 34):
        market.add(WEDNESDAY + n * DAY, move=-0.12 if n == 6 else None)
    assert days.run(market, WEDNESDAY + 33 * DAY)[0].good
    rows = days.bytes("outcomes.csv").decode().splitlines()[1:]
    assert len(rows) == 8 and all(row.startswith(str(WEDNESDAY)) for row in rows)
    assert any(",current,5,30,yes," in row for row in rows)


def test_overdue_facts_are_listed(days: Days) -> None:
    late = date(2027, 2, 10)
    assert days.run(Market(late), late)[0].good
    listed = days.json("status.json")["facts_to_recheck"]
    assert len(listed) == 5 and all("recheck was due 2027-0" in text for text in listed)


# The retry


def test_the_retry_stops_only_when_the_work_is_done(days: Days) -> None:
    assert not daily.done_today(days.state, WEDNESDAY)
    market = Market(WEDNESDAY - DAY)
    assert days.run(market, WEDNESDAY)[0].good
    assert not daily.done_today(days.state, WEDNESDAY)  # today's price has not come out yet
    market.add(WEDNESDAY)
    assert days.run(market, WEDNESDAY)[0].good
    assert daily.done_today(days.state, WEDNESDAY)
    assert not daily.done_today(days.state, WEDNESDAY + DAY)
    market.down = ("nbp",)
    days.run(market, WEDNESDAY)
    assert not daily.done_today(days.state, WEDNESDAY)
    (days.state / "status.json").write_text("{broken")
    assert not daily.done_today(days.state, WEDNESDAY)


# No price may be seen anywhere


def used(data: Path, market: Market, today: date) -> set[str]:
    """Every raw price of the run and every estimate, as they might be written."""
    numbers = [v for series in market.values.values() for v in series.values()]
    found = {f"{n:f}" for n in numbers} | {f"{float(n)}" for n in numbers}
    if (data / price_store.FILE).exists():
        book = build_book(price_store.read(data), DutyTable(FACTS), today=today)
        for estimate in book.estimates:
            for value in (estimate.per_gram, estimate.at(Decimal(22))):
                found |= {f"{value:.{places}f}" for places in range(7)}
                found |= {f"{value:,.0f}", f"{value:,.2f}", f"{value * 10:.0f}"}
    return found


def shown_prices(text: str, numbers: set[str]) -> set[str]:
    return set(re.findall(r"\d[\d,]*(?:\.\d+)?", text)) & numbers


def run_command(
    days: Days, market: Market, today: date, monkeypatch: pytest.MonkeyPatch, name: str
) -> tuple[int, str]:
    """The real command, as the workflow runs it. The files it wrote, and where its prices are."""
    out, days.data = days.root / name, days.root / f"data-{name}"
    real = daily.Job

    def job(*args: Any) -> daily.Job:
        return replace(real(*args), today=today, settings=QUICK, get=market.get, sleep=market.sleep)

    monkeypatch.setattr(cli.daily, "Job", job)
    code = main(
        ["daily", "--state", str(days.state), "--out", str(out), "--commit", COMMIT,
         "--data", str(days.data)]
    )  # fmt: skip
    monkeypatch.setattr(cli.daily, "Job", real)
    return code, "".join(path.read_text() for path in sorted(out.iterdir()))


def two_values(market: Market) -> None:
    """nbp.pl gives two prices for the newest day, and one of them is far too high."""
    rows = [{"data": str(max(market.values[Series.GOLD])), "cena": 431.87}] * 2
    market.garbage = json.dumps([rows[0], rows[1] | {"cena": 9431.87}]).encode()


def not_a_number(market: Market) -> None:
    market.garbage = b'[{"data": "2026-12-16", "cena": "431.87 zl"}]'


@pytest.mark.parametrize(
    "spoil",
    [
        None, nbp_down, not_json, two_values, not_a_number, rate_missing,
        set_newest(Series.GOLD, "31000.55"), set_newest(Series.RUPEE, "0.0453"),
    ],
)  # fmt: skip
def test_no_price_in_any_file_or_output(
    days: Days,
    spoil: Callable[[Market], None] | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    market = Market()
    if spoil:
        spoil(market)
    code, files = run_command(days, market, WEDNESDAY, monkeypatch, "run")
    assert code == (1 if spoil else 0)
    shown = capsys.readouterr()
    numbers = used(days.data, market, WEDNESDAY) | {"431.87", "9431.87"}
    assert len(numbers) > 1000
    assert shown_prices(files + shown.out + shown.err, numbers) == set()


def test_the_price_search_would_find_one(days: Days) -> None:
    market = Market()
    days.run(market, WEDNESDAY)
    numbers = used(days.data, market, WEDNESDAY)
    newest = f"{market.values[Series.GOLD][WEDNESDAY]}"
    assert shown_prices(f"it was {newest}.", numbers) == {newest}


def test_an_unexpected_error_shows_its_place_and_not_its_message(
    days: Days, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("the price was 431.87")

    monkeypatch.setattr(daily.prices, "build_book", fail)
    result, files = days.run(Market(), WEDNESDAY)
    assert not result.good and files == {"status.json"}
    assert re.fullmatch(r"Unexpected RuntimeError at test_daily\.py:\d+\.", days.reason)


def test_saving_errors_do_not_show_a_price(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_text("")
    with pytest.raises((price_store.PriceError, OSError)) as caught:
        price_store.fetch(
            blocked, WEDNESDAY, since=WEDNESDAY - 40 * DAY, get=Market().get, sleep=lambda _: None
        )
    assert not re.search(r"\d{3}\.\d\d", str(caught.value))


def test_the_command_will_not_mix_two_runs(tmp_path: Path) -> None:
    (tmp_path / "old").write_text("")
    args = ["daily", "--state", str(tmp_path), "--out", str(tmp_path), "--commit", COMMIT]
    assert main(args) == 1


# The contracts of the published files


def test_a_file_that_breaks_its_contract_is_never_published(
    days: Days, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The table's own check still passes: only the contract knows this field is not allowed."""
    market = Market()
    days.run(market, WEDNESDAY)
    market.add(WEDNESDAY + DAY)
    real = table.make

    def with_an_extra_field(*args: Any, **changes: Any) -> table.Made:
        made = real(*args, **changes)
        return replace(made, table=made.table | {"surprise": 1})

    monkeypatch.setattr(table, "make", with_an_extra_field)
    check_failure(days, market, WEDNESDAY + DAY, r"contract.*table\.json: surprise: extra")


@pytest.mark.parametrize("broken", [{"surprise": 1}, {"last_good": {1}}, {"last_good": 7}])
def test_a_status_that_breaks_its_contract_is_replaced_by_a_short_one(
    days: Days, monkeypatch: pytest.MonkeyPatch, broken: dict[str, Any]
) -> None:
    market = Market()
    days.run(market, WEDNESDAY)
    market.add(WEDNESDAY + DAY)
    real = daily._status  # pyright: ignore[reportPrivateUsage]

    def status_with_a_fault(*args: Any) -> dict[str, Any]:
        return {**real(*args), **broken}

    monkeypatch.setattr(daily, "_status", status_with_a_fault)
    if "last_good" in broken:  # the job sets this field itself, so go through _fail alone
        fail = daily._fail  # pyright: ignore[reportPrivateUsage]

        def fail_with_a_fault(job: daily.Job, old: Any, seen: Any, reason: str) -> daily.Result:
            return fail(job, {**old, **broken}, seen, reason)

        monkeypatch.setattr(daily, "_fail", fail_with_a_fault)
        nbp_down(market)
    before = {name: days.bytes(name) for name in ALL}
    result, files = days.run(market, WEDNESDAY + DAY)
    status = days.json("status.json")
    assert not result.good and files == {"status.json"}
    assert contracts.problems({"status.json": days.bytes("status.json")}) == []
    assert status["last_run"]["date"] == str(WEDNESDAY + DAY)
    assert status["last_run"]["result"] == "failed"
    assert "did not fit its contract" in status["last_run"]["reason"]
    if "last_good" not in broken:
        assert status["last_good"] == json.loads(before["status.json"])["last_good"]
    assert all(days.bytes(name) == before[name] for name in ALL - {"status.json"})


def test_a_broken_old_status_does_not_cost_a_day(days: Days) -> None:
    market = Market()
    days.run(market, WEDNESDAY)
    old = days.json("status.json")
    old["missed_weekdays"], old["last_run"] = ["2026-12-01", 5], None
    (days.state / "status.json").write_text(json.dumps(old))
    assert not daily.done_today(days.state, WEDNESDAY)
    market.add(WEDNESDAY + DAY)
    result, files = days.run(market, WEDNESDAY + DAY)
    assert result.good and files == ALL
    (warning,) = days.json("status.json")["last_run"]["warnings"]
    assert "Left out: last_run, missed_weekdays" in warning
