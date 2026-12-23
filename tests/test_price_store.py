"""Fetching and storing. Every response here is made up, and nothing touches the network."""

import json
import re
import urllib.error
from datetime import date, timedelta
from email.message import Message
from pathlib import Path

import pytest

from goldloan import price_store
from goldloan.cli import main
from goldloan.duty import DutyTable
from goldloan.facts import load_facts
from goldloan.price_store import MAX_DAYS, PriceError, fetch, parse_h10, parse_nbp, read, read_rows
from goldloan.prices import Series, build_book

TODAY = date(2013, 6, 28)
H10_PAGE = """<h5>Historical Rates</h5><span>(Rates in Indian rupees per U.S. dollar)</span>
<table><tr><th>Date</th><th>Rate</th></tr>
<tr><th> 3-JAN-00 </th><td> 43.5500 </td></tr>
<tr><th>25-JUN-13 </th><td> 80.0000 </td></tr>
<tr><th>26-JUN-13 </th><td> ND </td></tr>
<tr><th>27-JUN-13 </th><td> 80.5000 </td></tr></table>"""


class Server:
    """Answers like NBP and the Federal Reserve, with weekends missing."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.waits: list[float] = []
        self.failures: list[Exception] = []  # raised first, one for each request
        self.down: tuple[str, ...] = ()  # parts of addresses that always fail
        self.gold = "150.25"
        self.h10 = H10_PAGE

    def get(self, url: str) -> bytes | None:
        self.asked.append(url)
        if self.failures:
            raise self.failures.pop(0)
        if any(part in url for part in self.down):
            raise urllib.error.URLError("no route")
        if "federalreserve" in url:
            return self.h10.encode()
        found = re.search(r"/(\d{4}-\d\d-\d\d)/(\d{4}-\d\d-\d\d)/", url)
        assert found
        first, last = map(date.fromisoformat, found.groups())
        assert (last - first).days < MAX_DAYS
        days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
        days = [str(day) for day in days if day.weekday() < 5]
        if not days:
            return None
        if "cenyzlota" in url:
            rows = ",".join(f'{{"data":"{day}","cena":{self.gold}}}' for day in days)
            return f"[{rows}]".encode()
        rate = "0.0541" if "/inr/" in url else "4.328"
        rows = ",".join(f'{{"no":"x","effectiveDate":"{day}","mid":{rate}}}' for day in days)
        return f'{{"table":"A","code":"X","rates":[{rows}]}}'.encode()

    def fetch(self, directory: Path, today: date = TODAY) -> price_store.Fetched:
        return fetch(directory, today, get=self.get, sleep=self.waits.append)


def failure(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.org", code, "no", Message(), None)


def test_the_first_fetch_gets_everything_and_the_next_only_new_days(tmp_path: Path) -> None:
    server = Server()
    first = server.fetch(tmp_path)
    assert first.added[Series.GOLD] == 128 and not first.warnings
    stored = read(tmp_path)
    assert min(v.on for v in stored[Series.GOLD]) == date(2013, 1, 2)
    assert min(v.on for v in stored[Series.RUPEE]) == date(2012, 12, 17)
    assert str(stored[Series.GOLD][0].amount) == "150.25000000"
    assert [v.on for v in stored[Series.H10]] == [date(2013, 6, 25), date(2013, 6, 27)]
    assert len(server.waits) == len(server.asked) and min(server.waits) >= 2

    before = (tmp_path / price_store.FILE).read_bytes()
    server.asked.clear()
    assert not any(server.fetch(tmp_path).added.values())
    assert all("federalreserve" in url for url in server.asked)
    assert (tmp_path / price_store.FILE).read_bytes() == before

    server.asked.clear()
    assert server.fetch(tmp_path, TODAY + timedelta(days=3)).added[Series.GOLD] == 1
    assert "/cenyzlota/2013-06-29/2013-07-01/" in server.asked[0]


def test_each_row_keeps_its_source_day_and_hash(tmp_path: Path) -> None:
    Server().fetch(tmp_path)
    rows = read_rows(tmp_path)
    assert {row.source for row in rows} == {"nbp.pl", "Federal Reserve H.10"}
    assert {row.fetched_on for row in rows} == {TODAY}
    assert all(len(row.response_hash) == 64 for row in rows)


def test_a_weekend_with_nothing_published_is_not_an_error(tmp_path: Path) -> None:
    server = Server()
    server.fetch(tmp_path)
    assert not any(server.fetch(tmp_path, TODAY + timedelta(days=2)).added.values())


def test_brief_failures_are_tried_again(tmp_path: Path) -> None:
    server = Server()
    server.failures = [failure(503), urllib.error.URLError("reset")]
    assert server.fetch(tmp_path).added[Series.GOLD] == 128
    assert server.waits[:3] == sorted(server.waits[:3]) and server.waits[2] > server.waits[0]


@pytest.mark.parametrize("code", [403, 429])
def test_a_refusal_is_not_tried_again(tmp_path: Path, code: int) -> None:
    server = Server()
    server.failures = [failure(code)]
    with pytest.raises(PriceError, match=f"it answered {code}"):
        server.fetch(tmp_path)
    assert len(server.asked) == 1


@pytest.mark.parametrize("down", ["cenyzlota", "/inr/", "/usd/"])
def test_a_failed_fetch_leaves_the_last_good_data(tmp_path: Path, down: str) -> None:
    server = Server()
    server.fetch(tmp_path)
    before = (tmp_path / price_store.FILE).read_bytes()
    server.down = (down,)
    with pytest.raises(PriceError, match="could not be opened"):
        server.fetch(tmp_path, TODAY + timedelta(days=7))
    assert (tmp_path / price_store.FILE).read_bytes() == before
    assert [path.name for path in tmp_path.iterdir()] == [price_store.FILE]


def test_h10_is_only_a_check_so_its_failure_is_a_warning(tmp_path: Path) -> None:
    server = Server()
    server.down = ("federalreserve",)
    fetched = server.fetch(tmp_path)
    assert fetched.added[Series.GOLD] == 128 and fetched.added[Series.H10] == 0
    assert "exchange rate check was not updated" in fetched.warnings[0]


def test_a_changed_unit_is_refused_and_not_converted(tmp_path: Path) -> None:
    server = Server()
    server.gold = "4673.31"  # an ounce, not a gram
    with pytest.raises(PriceError, match="The unit may have changed"):
        server.fetch(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "body",
    [
        b"<html>blocked</html>",
        b"",
        b"[]]",
        b'{"data": 1}',
        b'[{"data":"2013-01-02"}]',
        b'[{"data":"02.01.2013","cena":150}]',
        b'[{"data":"2013-01-02","cena":"150"}]',
        b'[{"data":"2013-01-02","cena":NaN}]',
        b'[{"data":"2013-01-02","cena":1e400}]',
        b'[{"data":"2013-01-02","cena":150.123456789}]',
        b"\xff\xfe",
    ],
)
def test_an_unexpected_answer_is_refused(body: bytes) -> None:
    with pytest.raises(PriceError, match="not in the expected form"):
        parse_nbp(Series.GOLD, body)


def test_days_that_were_not_asked_for_are_refused(tmp_path: Path) -> None:
    body = json.dumps([{"data": "2020-01-02", "cena": 150}]).encode()
    with pytest.raises(PriceError, match="was not asked for"):
        fetch(tmp_path, TODAY, get=lambda _: body, sleep=lambda _: None)


@pytest.mark.parametrize(
    "page", ["", H10_PAGE.replace("Indian rupees", "pesos"), H10_PAGE.split("<table>")[0]]
)
def test_an_unexpected_h10_page_is_refused(page: str) -> None:
    with pytest.raises(PriceError, match=r"H\.10 page"):
        parse_h10(page.encode())


def test_a_damaged_file_gives_a_message_and_is_not_overwritten(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / price_store.FILE
    path.write_bytes(b"not a parquet file")
    with pytest.raises(PriceError, match="cannot be read"):
        Server().fetch(tmp_path)
    assert path.read_bytes() == b"not a parquet file"
    assert main(["prices", "latest", "--data", str(tmp_path)]) == 1
    assert "Type your lender's rate" in capsys.readouterr().err


def test_the_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert main(["prices", "latest", "--data", str(tmp_path)]) == 0
    assert "No price yet" in capsys.readouterr().out

    server = Server()
    monkeypatch.setattr(
        price_store,
        "fetch",
        lambda directory, today, until: server.fetch(directory),  # pyright: ignore
    )
    assert main(["prices", "fetch", "--data", str(tmp_path)]) == 0
    assert "gold 128" in capsys.readouterr().out
    assert main(["prices", "latest", "--data", str(tmp_path)]) == 0
    shown = capsys.readouterr().out
    assert "PRICES ARE OLD" in shown and "obtained 28.06.2013" in shown and "GST" in shown
    assert main(["prices", "check", "--data", str(tmp_path)]) == 0
    shown = capsys.readouterr().out
    assert "150.25" not in shown and "2 days compared with H.10" in shown

    server.down = ("nbp",)
    monkeypatch.setattr(
        price_store,
        "fetch",
        lambda directory, today, until: server.fetch(directory, TODAY + timedelta(days=7)),  # pyright: ignore
    )
    assert main(["prices", "fetch", "--data", str(tmp_path)]) == 1
    assert "stored prices are unchanged" in capsys.readouterr().err


def test_until_leaves_out_every_later_day_and_the_next_fetch_joins_on(tmp_path: Path) -> None:
    server = Server()
    cells = [("29-DEC-22", 82), ("30-DEC-22", 82), ("3-JAN-23", 82), ("4-JAN-23", 82)]
    rows = "".join(f"<tr><th>{day} </th><td> {rate}.0000 </td></tr>" for day, rate in cells)
    server.h10 = H10_PAGE.replace("</table>", f"{rows}</table>")
    end, today = date(2022, 12, 31), date(2023, 1, 6)
    fetch(tmp_path, today, until=end, get=server.get, sleep=server.waits.append)
    first = read_rows(tmp_path)
    assert {row.series for row in first} == set(Series)
    for series in Series:  # gold by publication day, the currencies and H.10 by rate day
        assert max(r.value.on for r in first if r.series is series) == date(2022, 12, 30)
    assert {row.fetched_on for row in first} == {today}  # the real day, not the cut-off
    assert not any(re.search(r"/2023-", url) for url in server.asked)

    server.asked.clear()
    server.fetch(tmp_path, today)
    both = read_rows(tmp_path)
    assert first == [row for row in both if row.value.on <= end]
    for series in (Series.GOLD, Series.RUPEE, Series.DOLLAR):
        added = [r.value.on for r in both if r.series is series and r.value.on > end]
        assert added == [date(2023, 1, n) for n in range(2, 7)]
    assert [r.value.on for r in both if r.series is Series.H10 and r.value.on > end] == [
        date(2023, 1, 3),
        date(2023, 1, 4),
    ]
    whole = tmp_path / "whole"
    server.fetch(whole, today)
    assert {(r.series, r.value) for r in both} == {(r.series, r.value) for r in read_rows(whole)}

    book = build_book(read(tmp_path), DutyTable(load_facts(Path("facts"))), today=today)
    january = next(e for e in book.estimates if e.dates.published_on > end)
    assert january.dates.published_on == date(2023, 1, 2)
    assert january.dates.rate_date == date(2022, 12, 30)


def test_until_after_today_changes_nothing(tmp_path: Path) -> None:
    server = Server()
    until = TODAY + timedelta(days=90)
    fetch(tmp_path, TODAY, until=until, get=server.get, sleep=server.waits.append)
    assert max(row.value.on for row in read_rows(tmp_path)) == TODAY
