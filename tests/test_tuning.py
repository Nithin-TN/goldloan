"""Choosing the settings. Every price here is made up."""

from datetime import date
from pathlib import Path

import pytest
from made_up import book_of, random_prices

from goldloan import tuning
from goldloan.cli import main, tune_report
from goldloan.prices import Book
from goldloan.tuning import (
    CUTOFF,
    LockedData,
    closes_and_weekdays,
    compare,
    targets,
)


def test_the_cut_off_is_the_end_of_2022() -> None:
    assert date(2022, 12, 31) == CUTOFF


@pytest.mark.parametrize("tune", [compare, targets, closes_and_weekdays])
def test_tuning_refuses_2023(tune: object) -> None:
    assert callable(tune)
    late = book_of(random_prices(900), date(2023, 1, 2))
    with pytest.raises(LockedData, match="1 prices were published after 2022-12-31"):
        tune(late)


def test_targets_end_by_the_cut_off_and_skip_missing_moves() -> None:
    last = date(2022, 12, 30)
    book = book_of(random_prices(900), last, doubtful=[600])
    found, removed = targets(book)
    dates = [e.dates.price_date for e in book.estimates]
    for target in found:
        assert target.on == book.estimates[target.start].dates.published_on
        # moves[start] is the first after the newest known price.
        assert dates[target.start] < target.on
        assert (dates[target.end] - target.on).days <= 29
        assert target.end == len(dates) - 1 or (dates[target.end + 1] - target.on).days > 29
        # The doubtful day spoils moves 599 and 600.
        assert target.end <= 599 or target.start > 600
    assert found[-1].on <= date(2022, 12, 1)
    # Every period of 20 to 22 moves that holds one of the two missing moves.
    assert 21 <= removed <= 24


def test_the_comparison_scores_every_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tuning, "PATHS", 200)
    monkeypatch.setattr(tuning, "FIRST", date(2022, 1, 3))
    book = book_of(random_prices(1000), date(2022, 12, 30))
    found = compare(book)
    assert set(found.qlike) == {
        "EWMA 0.94",
        "EWMA 0.97",
        "EWMA 0.99",
        "constant, all",
        "constant, last 250",
    }
    # The made-up volatility never changes, so the slowest candidates must do best.
    assert found.decay == 0.99
    assert found.volatility_moves is None
    assert set(found.brier) == {"EWMA 0.94", "EWMA 0.97", "EWMA 0.99"}


def test_closes_and_weekdays() -> None:
    whole = book_of(random_prices(261), date(2022, 12, 30))
    assert closes_and_weekdays(whole) == (260, 260)
    gappy = Book(tuple(e for i, e in enumerate(whole.estimates) if i % 10 != 5), (), (), {}, {})
    assert closes_and_weekdays(gappy) == (234, 260)


def test_the_report_has_every_score() -> None:
    found = tuning.Comparison(
        dates=10,
        removed=2,
        first=date(2016, 1, 4),
        last=date(2022, 11, 30),
        qlike={"EWMA 0.97": 0.2, "EWMA 0.99": 0.1},
        brier={"EWMA 0.97": 0.04, "EWMA 0.99": 0.05},
        closes=252,
        weekdays=261,
        decay=0.97,
        volatility_moves=250,
    )
    report = "\n".join(tune_report(found))
    for text in (
        "0.20000",
        "0.10000",
        "0.04000",
        "0.05000",
        "252 on 261",
        "C: EWMA 0.97",
        "A: constant, last",
    ):
        assert text in report


def test_tuning_without_prices(tmp_path: Path) -> None:
    assert main(["tune", "--data", str(tmp_path)]) == 1
