import warnings
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from goldloan import store
from goldloan.cli import main
from goldloan.facts import Fact, FactError, OverdueFactWarning, load_facts

SEED_FACTS = Path(__file__).parent.parent / "facts"
TODAY = date(2026, 12, 23)


def entry(**changes: Any) -> dict[str, Any]:
    return {
        "id": "example-rule",
        "topic": "Example",
        "statement": "An example rule.",
        "value": 75,
        "unit": "per cent",
        "source_url": "https://example.org/rule",
        "source_paragraph": "1",
        "as_of": date(2026, 12, 1),
        "effective_from": date(2026, 4, 1),
        "confidence": "verified",
        "recheck_by": date(2027, 6, 1),
    } | changes


def write(directory: Path, *entries: dict[str, Any]) -> Path:
    (directory / "facts.yaml").write_text(yaml.safe_dump(list(entries)), encoding="utf-8")
    return directory


@pytest.fixture
def seed_db(tmp_path: Path) -> Path:
    path = tmp_path / "facts.db"
    store.build(load_facts(SEED_FACTS, today=TODAY), path)
    return path


@pytest.mark.parametrize("field", ["source_url", "source_paragraph"])
@pytest.mark.parametrize("value", ["absent", None, "", "  "])
def test_missing_source_fails(tmp_path: Path, field: str, value: str | None) -> None:
    fact = entry(**{field: value})
    if value == "absent":
        del fact[field]
    with pytest.raises(FactError, match=f"example-rule: {field}"):
        load_facts(write(tmp_path, fact), today=TODAY)


def test_failed_build_exits_nonzero_and_keeps_the_last_good_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "build" / "facts.db"
    args = ["build", "--facts", str(tmp_path), "--db", str(db)]
    write(tmp_path, entry())
    assert main(args) == 0
    good = db.read_bytes()

    fact = entry()
    del fact["source_url"]
    write(tmp_path, fact)
    assert main(args) == 1
    assert "source_url: Field required" in capsys.readouterr().err
    assert db.read_bytes() == good


def test_overdue_recheck_warns_but_loads(tmp_path: Path) -> None:
    write(tmp_path, entry(recheck_by=date(2026, 12, 22)))
    with pytest.warns(OverdueFactWarning, match="example-rule"):
        assert len(load_facts(tmp_path, today=TODAY)) == 1


def test_recheck_due_today_or_on_a_closed_version_does_not_warn(tmp_path: Path) -> None:
    write(
        tmp_path,
        entry(recheck_by=TODAY),
        entry(
            id="closed",
            as_of=date(2026, 5, 1),
            recheck_by=date(2026, 6, 1),
            effective_to=date(2026, 7, 1),
        ),
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        load_facts(tmp_path, today=TODAY)


def test_superseded_fact_stays_readable(tmp_path: Path) -> None:
    old = entry(effective_from=date(2020, 1, 1), effective_to=date(2026, 3, 31), value=70)
    new = entry(supersedes="example-rule")
    db = tmp_path / "facts.db"
    store.build(load_facts(write(tmp_path, new, old), today=TODAY), db)

    assert [fact.value for fact in store.history(db, "example-rule")] == [70, 75]
    before = store.in_force(db, "example-rule", date(2026, 3, 31))
    after = store.in_force(db, "example-rule", date(2026, 4, 1))
    assert before is not None and before.value == 70
    assert after is not None and after.value == 75
    assert store.in_force(db, "example-rule", date(2019, 1, 1)) is None


@pytest.mark.parametrize(
    "second",
    [
        entry(),
        entry(effective_from=date(2026, 6, 1)),
        entry(effective_from=None),
        entry(effective_from=date(2020, 1, 1), effective_to=date(2026, 4, 1)),
    ],
    ids=["identical", "later start", "unknown start", "one shared day"],
)
def test_two_active_facts_with_the_same_id_fail(tmp_path: Path, second: dict[str, Any]) -> None:
    with pytest.raises(FactError, match="example-rule: two versions are active"):
        load_facts(write(tmp_path, entry(), second), today=TODAY)


@pytest.mark.parametrize("target", ["example-rule", "no-such-rule"])
def test_superseding_nothing_fails(tmp_path: Path, target: str) -> None:
    with pytest.raises(FactError, match=f"supersedes {target}"):
        load_facts(write(tmp_path, entry(supersedes=target)), today=TODAY)


@pytest.mark.parametrize(
    "changes",
    [
        {"surprise": 1},
        {"confidence": "certain"},
        {"effective_to": date(2026, 3, 31)},
        {"recheck_by": date(2026, 11, 30)},
        {"value": float("nan")},
    ],
    ids=["unknown field", "unknown confidence", "ends before start", "recheck before check", "nan"],
)
def test_malformed_facts_fail(tmp_path: Path, changes: dict[str, Any]) -> None:
    with pytest.raises(FactError):
        load_facts(write(tmp_path, entry(**changes)), today=TODAY)


@pytest.mark.parametrize(
    ("name", "text", "message"),
    [
        ("facts.yaml", "- id: a\n  id: b\n", "repeated key: id"),
        ("facts.yaml", "id: a\n", "expected a list"),
        ("facts.yaml", "- [", "not valid YAML"),
        ("facts.yml", "[]", "rename to .yaml"),
        ("notes.txt", "", "no facts found"),
    ],
)
def test_unusable_files_fail(tmp_path: Path, name: str, text: str, message: str) -> None:
    (tmp_path / name).write_text(text, encoding="utf-8")
    with pytest.raises(FactError, match=message):
        load_facts(tmp_path, today=TODAY)


def test_search_finds_paragraph_20(seed_db: Path) -> None:
    assert [f.id for f in store.search(seed_db, "paragraph 20")] == ["ltv-maintained-through-tenor"]
    assert "ltv-maintained-through-tenor" in [f.id for f in store.search(seed_db, "maintain LTV")]


def test_seed_facts_survive_the_database(seed_db: Path) -> None:
    for fact in load_facts(SEED_FACTS, today=TODAY):
        assert store.history(seed_db, fact.id) == [fact]


@given(text=st.text())
def test_search_accepts_any_text(tmp_path_factory: pytest.TempPathFactory, text: str) -> None:
    db = tmp_path_factory.getbasetemp() / "any-text.db"
    if not db.exists():
        store.build([Fact.model_validate(entry())], db)
    store.search(db, text)
