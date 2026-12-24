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
from goldloan.facts import (
    Document,
    FactError,
    Kind,
    Lender,
    OverdueFactWarning,
    load_facts,
    read_entries,
)

REAL_FACTS = Path(__file__).parent.parent / "facts"
TODAY = date(2026, 12, 23)
BANK = Lender.COMMERCIAL_BANK


DOCUMENTS = [
    {"key": "bank-rules", "title": "Bank rules", "url": "https://example.org/bank",
     "lender": "commercial-bank", "country": "IN", "kind": "law"},
    {"key": "nbfc-rules", "title": "NBFC rules", "url": "https://example.org/nbfc",
     "lender": "nbfc", "country": "IN", "kind": "law"},
]  # fmt: skip


def entry(**changes: Any) -> dict[str, Any]:
    return {
        "id": "example-rule",
        "topic": "Example",
        "statement": "An example rule.",
        "quote": "an example of 75 per cent",
        "value": 75,
        "unit": "per cent",
        "cite": {"bank-rules": "1"},
        "as_of": date(2026, 12, 1),
        "effective_from": date(2026, 4, 1),
        "confidence": "verified",
        "recheck_by": date(2027, 6, 1),
    } | changes


def write(
    directory: Path, *entries: dict[str, Any], documents: list[dict[str, Any]] = DOCUMENTS
) -> Path:
    (directory / "documents.yaml").write_text(yaml.safe_dump(documents), encoding="utf-8")
    (directory / "facts.yaml").write_text(yaml.safe_dump(list(entries)), encoding="utf-8")
    return directory


@pytest.fixture
def real_db(tmp_path: Path) -> Path:
    path = tmp_path / "facts.db"
    store.build(load_facts(REAL_FACTS, today=TODAY), path)
    return path


@pytest.mark.parametrize(
    "cite", ["absent", None, {}, {"bank-rules": ""}, {"bank-rules": "  "}, {"bank-rules": None}]
)
def test_missing_source_fails(tmp_path: Path, cite: Any) -> None:
    fact = entry(cite=cite)
    if cite == "absent":
        del fact["cite"]
    with pytest.raises(FactError, match="example-rule: cite"):
        load_facts(write(tmp_path, fact), today=TODAY)


def test_citing_an_unknown_document_fails(tmp_path: Path) -> None:
    write(tmp_path, entry(cite={"typo-rules": "1"}))
    with pytest.raises(FactError, match="example-rule: cites typo-rules"):
        load_facts(tmp_path, today=TODAY)


@pytest.mark.parametrize(
    ("documents", "message"),
    [
        ([{k: v for k, v in DOCUMENTS[0].items() if k != "url"}], "bank-rules: url"),
        ([DOCUMENTS[0], DOCUMENTS[0]], "share a key"),
        *(
            ([{k: v for k, v in DOCUMENTS[0].items() if k != field}], f"bank-rules: {field}: Field")
            for field in ("country", "kind")
        ),
        ([DOCUMENTS[0] | {"country": "India"}], "bank-rules: country"),
        ([DOCUMENTS[0] | {"country": False}], "bank-rules: country"),  # YAML reads NO as false
        ([DOCUMENTS[0] | {"kind": "rule"}], "bank-rules: kind"),
        ([DOCUMENTS[0] | {"kind": "report"}], "cites bank-rules, a report, so it is not verified"),
        ([DOCUMENTS[0] | {"kind": "lender-policy"}], "a lender-policy, so it is not verified"),
    ],
)
def test_bad_documents_fail(tmp_path: Path, documents: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(FactError, match=message):
        load_facts(write(tmp_path, entry(), documents=documents), today=TODAY)


def test_only_unverified_facts_may_lack_a_quote(tmp_path: Path) -> None:
    load_facts(write(tmp_path, entry(quote=None, value=None, confidence="unverified")), today=TODAY)
    with pytest.raises(FactError, match="needs a quote"):
        load_facts(write(tmp_path, entry(quote=None, value=None)), today=TODAY)


@pytest.mark.parametrize(
    ("quote", "value"),
    [
        ("seven working days", 7),
        ("From 10% to Nil", 0),
        ("above ₹2.5 lakh", 250000),
        ("₹5,000 for each day", 5000),
        ("1 kilogram for gold", {"grams": 1000}),
        (["not less than 90 per cent", "less than 85%"], [{"first": 90}, {"later": 85}]),
        ("no numbers", None),
        ("no numbers", True),
        ("no numbers", "words_only"),
    ],
)
def test_numbers_found_in_a_quote_pass(tmp_path: Path, quote: Any, value: Any) -> None:
    load_facts(write(tmp_path, entry(quote=quote, value=value)), today=TODAY)


@pytest.mark.parametrize(
    ("quote", "value", "message"),
    [
        ("the preceding 30 days", {"days": 31}, "value has 31, which no quote contains"),
        ("at least 175 or 7.5 or 75A", 75, "value has 75,"),
        ("30 days", "average_30_days", "hides a number in text"),
        ("30 days", {"average_30_days": True}, "hides a number in text"),
    ],
)
def test_numbers_not_in_a_quote_fail(tmp_path: Path, quote: str, value: Any, message: str) -> None:
    with pytest.raises(FactError, match=message):
        load_facts(write(tmp_path, entry(quote=quote, value=value)), today=TODAY)


def test_a_number_may_be_excepted_only_with_a_reason_and_a_need(tmp_path: Path) -> None:
    allowed = entry(value=[0, 75], unquoted_numbers={0: "The table has no lower bound"})
    load_facts(write(tmp_path, allowed), today=TODAY)
    with pytest.raises(FactError, match="unquoted_numbers"):
        load_facts(write(tmp_path, allowed | {"unquoted_numbers": {0: ""}}), today=TODAY)
    with pytest.raises(FactError, match="needs no exception"):
        load_facts(write(tmp_path, allowed | {"value": 75}), today=TODAY)


def test_a_document_for_all_lenders_gives_each_a_fact(tmp_path: Path) -> None:
    documents = [DOCUMENTS[0] | {"lender": "all"}]
    facts = load_facts(write(tmp_path, entry(), documents=documents), today=TODAY)
    assert {fact.lender for fact in facts} == set(Lender)


def test_sources_nobody_can_check_are_listed_and_not_counted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    documents = [DOCUMENTS[0] | {"checked_by_hand": date(2026, 12, 23)}]
    unread = entry(id="unread-rule", quote=None, value=None, confidence="unverified")
    write(tmp_path, entry(), unread, documents=documents)
    assert main(["check-sources", "--facts", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    assert "0 quotes in 0 citations checked" in printed
    assert "NOT CHECKED, last read by hand on 2026-12-23: example-rule" in printed
    assert "NOT CHECKED, no quote (unverified): unread-rule" in printed


def test_each_citation_becomes_a_fact_for_its_lender(tmp_path: Path) -> None:
    write(tmp_path, entry(cite={"bank-rules": "45", "nbfc-rules": "44"}))
    facts = load_facts(tmp_path, today=TODAY)
    assert [(f.lender, f.source_paragraph, str(f.source_url)) for f in facts] == [
        (Lender.COMMERCIAL_BANK, "45", "https://example.org/bank"),
        (Lender.NBFC, "44", "https://example.org/nbfc"),
    ]


def test_failed_build_exits_nonzero_and_keeps_the_last_good_database(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "build" / "facts.db"
    args = ["build", "--facts", str(tmp_path), "--db", str(db)]
    write(tmp_path, entry())
    assert main(args) == 0
    good = db.read_bytes()

    fact = entry()
    del fact["cite"]
    write(tmp_path, fact)
    assert main(args) == 1
    assert "cite: Field required" in capsys.readouterr().err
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
    old = entry(
        effective_from=date(2020, 1, 1), effective_to=date(2026, 3, 31), value=70, quote="70"
    )
    new = entry(supersedes="example-rule")
    db = tmp_path / "facts.db"
    store.build(load_facts(write(tmp_path, new, old), today=TODAY), db)

    assert [fact.value for fact in store.history(db, "example-rule", BANK)] == [70, 75]
    before = store.in_force(db, "example-rule", BANK, date(2026, 3, 31))
    after = store.in_force(db, "example-rule", BANK, date(2026, 4, 1))
    assert before is not None and before.value == 70
    assert after is not None and after.value == 75
    assert store.in_force(db, "example-rule", BANK, date(2019, 1, 1)) is None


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
        ("facts.yaml", "[]", "no facts found"),
        ("facts.yml", "[]", "rename to .yaml"),
    ],
)
def test_unusable_files_fail(tmp_path: Path, name: str, text: str, message: str) -> None:
    write(tmp_path, entry())
    (tmp_path / name).write_text(text, encoding="utf-8")
    with pytest.raises(FactError, match=message):
        load_facts(tmp_path, today=TODAY)


def test_missing_documents_file_fails(tmp_path: Path) -> None:
    write(tmp_path, entry())
    (tmp_path / "documents.yaml").unlink()
    with pytest.raises(FactError, match=r"documents\.yaml: missing"):
        load_facts(tmp_path, today=TODAY)


@pytest.mark.parametrize(("lender", "paragraph"), [(BANK, "45"), (Lender.NBFC, "44")])
def test_search_by_paragraph_and_lender(real_db: Path, lender: Lender, paragraph: str) -> None:
    found = store.search(real_db, f"paragraph {paragraph}", lender)
    assert "ltv-maintained-through-tenor" in [f.id for f in found]
    assert {f.lender for f in found} == {lender}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("reserve price", "auction-reserve-price"),
        ("surplus", "auction-surplus-refund"),
        ("breached", "ltv-breach-action-is-lender-policy"),
        ("bullet maturity", "bullet-loan-ltv-basis"),
        ("bullet limit", "bullet-loan-tier-basis"),
        ("late compensation", "late-release-compensation"),
        ("two months", "auction-delay-reported"),
        ("farm credit", "income-generating-loan-definition"),
        ("ombudsman", "ombudsman-complaint"),
        ("complain commercial judgment", "ombudsman-complaint"),
        ("heirs lost", "loss-reported-to-borrower"),
    ],
)
def test_search_finds_the_rule_a_borrower_asks_about(
    real_db: Path, text: str, expected: str
) -> None:
    assert expected in [f.id for f in store.search(real_db, text, Lender.NBFC)]


def test_search_puts_ended_rules_last(real_db: Path) -> None:
    ended = [f.effective_to is not None for f in store.search(real_db, "reserve price")]
    assert True in ended and ended == sorted(ended)


def test_every_current_rule_covers_every_lender() -> None:
    covered: dict[str, set[Lender | None]] = {}
    for fact in load_facts(REAL_FACTS, today=TODAY):
        if fact.effective_to is None and fact.confidence == "verified":
            covered.setdefault(fact.id, set()).add(fact.lender)
    assert covered
    # Import duty is the same for everyone, so it belongs to no lender. Nothing else may.
    duty = {"gold-basic-duty", "gold-import-cess", "gold-import-surcharge"}
    assert all(
        lenders == ({None} if fact_id in duty else set(Lender))
        for fact_id, lenders in covered.items()
    )


def test_every_version_of_the_duty_belongs_to_no_lender() -> None:
    facts = [f for f in load_facts(REAL_FACTS, today=TODAY) if f.topic == "Import duty"]
    assert {f.id for f in facts} == {
        "gold-basic-duty",
        "gold-import-cess",
        "gold-import-surcharge",
        "gold-older-education-cess",
    }
    assert {f.lender for f in facts} == {None}


@pytest.mark.parametrize(
    ("on", "lender", "expected"),
    [
        (date(2025, 11, 27), Lender.LOCAL_AREA_BANK, "stayed under the older ones"),
        (date(2025, 11, 27), BANK, "stayed under the older ones"),
        (date(2025, 11, 28), Lender.LOCAL_AREA_BANK, "left out the sentence"),
        (date(2025, 11, 28), BANK, "is not confirmed"),
        (date(2026, 3, 31), Lender.NBFC, "stayed under the older ones"),
    ],
)
def test_what_the_rbi_said_about_older_loans_depends_on_the_lender(
    real_db: Path, on: date, lender: Lender, expected: str
) -> None:
    fact = store.in_force(real_db, "older-loans-transition", lender, on)
    assert fact is not None and expected in fact.statement


# Typed in by hand. Every source not listed here must be law.
KINDS = {
    "guidance": {
        "ombudsman-faq", "pib-2013-gold", "budget-2018-memo", "budget-2019-memo",
        "budget-2021-letter", "budget-2023-letter", "budget-2024-letter",
    },
    "report": {"bt-auction-delay", "bt-margin-calls", "icra-banks", "icra-nbfcs"},
    "lender-policy": {"lt-finance-2026-10"},
}  # fmt: skip


def test_every_source_has_the_kind_chosen_by_hand() -> None:
    documents, problems = read_entries(REAL_FACTS / "documents.yaml", Document)
    assert not problems and len(documents) == 47
    assert {document.country for document in documents} == {"IN"}
    for kind in Kind:
        if kind is not Kind.LAW:
            assert {d.key for d in documents if d.kind is kind} == KINDS[kind]


def test_a_fact_takes_country_and_kind_from_its_source(real_db: Path) -> None:
    fact = store.in_force(real_db, "older-loans-lender-view", None, TODAY)
    assert fact is not None
    assert (fact.country, fact.kind, fact.document) == ("IN", "lender-policy", "lt-finance-2026-10")


def search_command(db: Path, *words: str) -> int:
    return main(["search", *words, "--db", str(db)])


@pytest.mark.parametrize(
    ("words", "source", "warned"),
    [
        (["two months"], "[IN, report]", True),
        (["L&T"], "[IN, lender-policy]", True),
        (["surplus", "--lender", "nbfc", "--country", "in"], "[IN, law]", False),
        (["ombudsman free"], "[IN, guidance]", False),
    ],
)
def test_search_shows_the_source_and_never_calls_a_report_a_rule(
    real_db: Path, capsys: pytest.CaptureFixture[str], words: list[str], source: str, warned: bool
) -> None:
    assert search_command(real_db, *words) == 0
    printed = capsys.readouterr().out
    assert source in printed
    assert ("NOT A RULE" in printed) is warned


@pytest.mark.parametrize(
    "country", ["AE", "ae", "", "India", "x; DROP TABLE facts", "\u0131n\u0131"]
)
def test_a_country_we_do_not_cover_gets_the_plain_message(
    real_db: Path, capsys: pytest.CaptureFixture[str], country: str
) -> None:
    assert search_command(real_db, "reserve price", "--country", country) == 0
    assert capsys.readouterr() == ("We don't cover this country yet\n", "")


def test_another_country_never_changes_what_india_finds(tmp_path: Path) -> None:
    """The ranking counts words, so a filter after the search would let AE's rules reorder ours."""
    abroad = DOCUMENTS[0] | {"key": "abroad", "country": "AE", "url": "https://example.org/ae"}
    # At home "auction" is the rarer word, so the rule that repeats it comes first. Forty rules
    # abroad make it common, and in a shared index the other rule would come first.
    ours = [
        entry(id="ours-gold", statement="gold gold auction"),
        entry(id="ours-auction", statement="auction auction gold"),
        *(entry(id=f"ours-more-{n}", statement="gold coin") for n in range(3)),
        *(entry(id=f"ours-other-{n}", statement="silver coin") for n in range(6)),
    ]
    theirs = [
        entry(id=f"theirs-{n}", statement="auction coin", cite={"abroad": "1"}) for n in range(40)
    ]
    orders: list[list[str]] = []
    for name, entries in (("alone", ours), ("mixed", [*ours, *theirs])):
        (tmp_path / name).mkdir()
        write(tmp_path / name, *entries, documents=[*DOCUMENTS, abroad])
        db = tmp_path / f"{name}.db"
        store.build(load_facts(tmp_path / name, today=TODAY), db)
        orders.append([f.id for f in store.search(db, "gold auction", BANK)])
    assert orders == [["ours-auction", "ours-gold"]] * 2
    assert {f.country for f in store.search(tmp_path / "mixed.db", "auction", country="AE")} == {
        "AE"
    }


def test_real_facts_survive_the_database(real_db: Path) -> None:
    for fact in load_facts(REAL_FACTS, today=TODAY):
        assert store.in_force(real_db, fact.id, fact.lender, fact.starts) == fact


@pytest.fixture(scope="module")
def shared_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Built before Hypothesis starts its clock. Building it inside the first example took 92 ms
    on an idle machine and up to 348 ms on a busy one, against a limit of 200 ms."""
    path = tmp_path_factory.mktemp("shared") / "facts.db"
    store.build(load_facts(REAL_FACTS, today=TODAY), path)
    return path


@given(text=st.text())
def test_search_accepts_any_text(shared_db: Path, text: str) -> None:
    store.search(shared_db, text)
