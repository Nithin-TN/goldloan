"""The labels of the borrower questions. Expected results were worked out by hand first."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from goldloan import questions
from goldloan.cli import main
from goldloan.facts import Fact, Lender, load_facts
from goldloan.questions import Bank, Gap, Outcome, Part, Question, QuestionError, Style, When

ROOT = Path(__file__).parent.parent
EVALUATION = ROOT / "evaluation"
FACTS = load_facts(ROOT / "facts", today=date(2026, 12, 23))
BANK = questions.load(EVALUATION, FACTS)
ASKED = date(2026, 12, 24)
GAP = {
    "id": "example-gap", "topic": "charges", "missing": "An example", "source": "law",
    "where": "Not found", "never": False,
}  # fmt: skip


def ask(*parts: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return {
        "id": "q-example", "text": "will they sell my gold", "origin": "drafted",
        "style": "plain", "topic": "auction", "country": "IN", "lender": "nbfc",
        "asked_on": ASKED, "loan_date": date(2025, 3, 15), "outcome": "answerable",
        "sure": "high", "label_checked": False,
        "parts": [{"asks": "The rule"} | part for part in parts],
    } | changes  # fmt: skip


def problems(tmp_path: Path, *entries: dict[str, Any], gaps: Any = ()) -> str:
    """What the check says, or nothing if it passes."""
    for name, content in (("questions-tuning.yaml", entries), ("gaps.yaml", gaps)):
        (tmp_path / name).write_text(yaml.safe_dump(list(content)), encoding="utf-8")
    try:
        questions.load(tmp_path, FACTS)
    except QuestionError as error:
        return str(error)
    return ""


def label(fact: str, when: str = "now") -> dict[str, Any]:
    return {"facts": [fact], "when": when}


def versions(lender: str, loan: date, fact: str, when: str) -> list[Fact]:
    question = Question.model_validate(ask(label(fact, when), lender=lender, loan_date=loan))
    return questions.applying(question, question.parts[0], fact, FACTS)


# The cases worked out by hand


def test_case_a_a_fact_that_does_not_exist(tmp_path: Path) -> None:
    found = problems(tmp_path, ask(label("auction-notise")))
    assert found == "q-example: no fact called auction-notise"


def test_case_b_a_rule_for_banks_does_not_answer_an_nbfc_borrower(tmp_path: Path) -> None:
    older = label("older-ltv-maintained", "at-loan")
    assert "q-example: older-ltv-maintained covers commercial-bank" in problems(
        tmp_path, ask(older)
    )
    assert problems(tmp_path, ask(older, lender="commercial-bank")) == ""


@pytest.mark.parametrize(
    ("lender", "paragraph", "since"),
    [("nbfc", "43", date(2014, 1, 8)), ("commercial-bank", "44", date(2021, 4, 1))],
)
def test_case_c_a_loan_of_march_2025_has_two_limits(
    lender: str, paragraph: str, since: date
) -> None:
    march = date(2025, 3, 15)
    [now] = versions(lender, march, "ltv-limits", "now")
    [then] = versions(lender, march, "older-ltv-limit", "at-loan")
    assert (now.source_paragraph, now.starts) == (paragraph, date(2026, 4, 1))
    assert (then.value, then.starts) == (75, since)


@pytest.mark.parametrize("lender", [str(x) for x in Lender if x not in ("nbfc", "commercial-bank")])
def test_case_c_the_other_lenders_have_no_older_limit(tmp_path: Path, lender: str) -> None:
    assert problems(tmp_path, ask(label("ltv-limits"), lender=lender)) == ""
    found = problems(tmp_path, ask(label("older-ltv-limit", "at-loan"), lender=lender))
    assert "older-ltv-limit covers commercial-bank, nbfc" in found


def test_case_c_an_ended_rule_is_never_todays_answer(tmp_path: Path) -> None:
    found = problems(tmp_path, ask(label("older-ltv-limit", "now")))
    assert found == "q-example: older-ltv-limit was not in force on 2026-12-24 (now)"
    found = problems(tmp_path, ask(label("ltv-limits", "at-loan")))
    assert found == "q-example: ltv-limits was not in force on 2025-03-15 (at-loan)"


@pytest.mark.parametrize("when", ["now", "at-loan"])
def test_case_d_a_new_loan_never_had_the_older_limit(tmp_path: Path, when: str) -> None:
    new = date(2026, 5, 15)
    found = problems(tmp_path, ask(label("older-ltv-limit", when), loan_date=new))
    assert "older-ltv-limit was not in force" in found
    assert problems(tmp_path, ask(label("ltv-limits", when), loan_date=new)) == ""


def test_case_e_half_an_answer_is_a_gap(tmp_path: Path) -> None:
    both = [label("auction-notice"), {"gap": "example-gap"}]
    assert problems(tmp_path, ask(*both, outcome="gap"), gaps=[GAP]) == ""
    assert "its parts make it gap" in problems(tmp_path, ask(*both), gaps=[GAP])
    found = problems(tmp_path, ask(label("auction-notice"), {}))
    assert "q-example: Value error, answerable: a part has no fact" in found


def test_case_f_an_out_of_scope_question_has_no_facts(tmp_path: Path) -> None:
    assert problems(tmp_path, ask({}, outcome="out-of-scope")) == ""
    found = problems(tmp_path, ask(label("auction-notice"), outcome="out-of-scope"))
    assert "q-example: Value error, an out-of-scope question has facts" in found


# The other checks. Cases g and h are in test_facts.py


def test_an_unknown_loan_date_allows_only_todays_rules(tmp_path: Path) -> None:
    assert problems(tmp_path, ask(label("auction-notice"), loan_date="unknown")) == ""
    found = problems(tmp_path, ask(label("older-ltv-limit", "at-loan"), loan_date="unknown"))
    assert "the loan date is unknown" in found
    found = problems(tmp_path, ask(label("older-loans-transition"), loan_date="unknown"))
    assert "older-loans-transition was not in force" in found


def test_an_unknown_lender_needs_a_rule_for_every_lender(tmp_path: Path) -> None:
    unknown: dict[str, Any] = {"lender": "unknown"}
    assert problems(tmp_path, ask(label("ltv-limits"), **unknown)) == ""
    assert problems(tmp_path, ask(label("auction-delay-reported"), **unknown)) == ""
    found = problems(tmp_path, ask(label("older-ltv-limit", "at-loan"), **unknown))
    assert "older-ltv-limit covers commercial-bank, nbfc, and the lender is unknown" in found


def test_an_unclear_question_is_asked_back_first(tmp_path: Path) -> None:
    back: dict[str, Any] = {"outcome": "ask-back", "ask_back": "Which charge is it?"}
    assert problems(tmp_path, ask({}, **back)) == ""
    assert problems(tmp_path, ask(label("auction-notice"), **back)) == ""
    assert "no fact called no-such" in problems(tmp_path, ask(label("no-such"), **back))
    pair = "ask_back and the outcome ask-back go together"
    assert pair in problems(tmp_path, ask({}, outcome="ask-back"))
    assert pair in problems(tmp_path, ask(label("auction-notice"), ask_back="Which charge?"))
    refused = ask({}, outcome="out-of-scope", ask_back="Which charge?")
    assert "an out-of-scope question has an ask_back" in problems(tmp_path, refused)


def test_the_exception_is_for_one_fact_and_ends_with_it(tmp_path: Path) -> None:
    transition = label("older-loans-transition")
    assert problems(tmp_path, ask(transition, loan_date=date(2026, 3, 31))) == ""
    after = problems(tmp_path, ask(transition, loan_date=date(2026, 4, 1)))
    assert "older-loans-transition was not in force" in after
    other = problems(tmp_path, ask(label("auction-current-value")))
    assert "auction-current-value was not in force" in other


def test_an_unverified_fact_only_says_not_settled(tmp_path: Path) -> None:
    december: dict[str, Any] = {"lender": "commercial-bank", "loan_date": date(2025, 12, 9)}
    transition = label("older-loans-transition")
    assert "is unverified" in problems(tmp_path, ask(transition, **december))
    assert problems(tmp_path, ask(transition | {"not_settled": True}, **december)) == ""


def test_a_rule_belongs_to_one_country(tmp_path: Path) -> None:
    found = problems(tmp_path, ask(label("auction-notice"), country="AE"))
    assert found == "q-example: auction-notice is not a rule in AE"


def test_two_questions_may_not_share_an_id_or_a_text(tmp_path: Path) -> None:
    first = ask(label("auction-notice"))
    assert "two questions have this id" in problems(tmp_path, first, first)
    again = first | {"id": "q-again", "text": "Will they SELL, my gold?!"}
    assert problems(tmp_path, first, again) == "q-again: same text as q-example"


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("call me 98765 43210", "phone or account"),
        ("call +91-98765-43210", "phone or account"),
        ("loan no 0012345678 is over", "phone or account"),
        ("write to someone@example.com", "email or payment"),
        ("i paid to someone@upi", "email or payment"),
        ("took 2,50,000 on 35 gram in 2025, paid 12000", ""),
    ],
)
def test_nothing_may_identify_a_person(tmp_path: Path, text: str, found: str) -> None:
    for place in ({"text": text}, {"note": text}):
        said = problems(tmp_path, ask(label("auction-notice"), **place))
        assert (found in said and "q-example" in said) if found else said == ""


@pytest.mark.parametrize(
    ("changes", "found"),
    [
        ({"surprise": 1}, "surprise: Extra inputs"),
        ({"style": "angry"}, "style: Input should be"),
        ({"parts": []}, "at least one part"),
        ({"web_trap": True}, "needs a note"),
        ({"loan_date": date(2027, 1, 1)}, "loan_date is after asked_on"),
        ({"parts": [{"asks": "x", "facts": ["auction-notice"], "tool": "odds"}]}, "never two"),
        ({"parts": [{"asks": "x", "facts": ["auction-notice"] * 2}]}, "listed twice"),
        ({"parts": [{"asks": "x", "gap": "no-such"}], "outcome": "gap"}, "no gap called no-such"),
        ({"parts": [{"asks": "x", "tool": "oracle"}], "outcome": "tool"}, "tool: Input should be"),
    ],
)
def test_a_malformed_question_is_named(tmp_path: Path, changes: dict[str, Any], found: str) -> None:
    said = problems(tmp_path, ask(label("auction-notice")) | changes)
    assert "q-example: " in said and found in said


def test_the_gap_list_must_be_sound(tmp_path: Path) -> None:
    question = ask({"gap": "example-gap"}, outcome="gap")
    assert "two gaps have the same id" in problems(tmp_path, question, gaps=[GAP, GAP])
    assert "example-gap: no question needs it" in problems(
        tmp_path, ask(label("auction-notice")), gaps=[GAP]
    )
    dead = GAP | {"answered_by": "no-such-fact"}
    assert "example-gap: no fact called no-such-fact" in problems(tmp_path, question, gaps=[dead])
    assert "no questions found" in problems(tmp_path)


# The real questions


def test_the_real_questions_have_the_agreed_mix() -> None:
    found = BANK.questions
    assert len(found) >= 104
    tricky = {Style.MISSPELLED, Style.VAGUE, Style.TWO_PART, Style.WRONG_ASSUMPTION}
    assert 3 * sum(q.style in tricky for q in found) >= len(found)
    assert {q.outcome for q in found} == set(Outcome)
    assert {q.lender for q in found} >= set(Lender) - {Lender.LOCAL_AREA_BANK}
    assert all(q.asked_on == ASKED for q in found if q.origin == "drafted")


def test_unverified_facts_stand_behind_few_labels() -> None:
    assert [q.id for q in BANK.questions if any(p.not_settled for p in q.parts)] == ["ol-06"]


def test_the_vague_questions_are_asked_back() -> None:
    asked = {q.id for q in BANK.questions if q.ask_back}
    assert asked == {"ch-11", "rn-10", "gr-06", "au-11", "mc-06"}


def test_labels_corrected_by_the_user_stay_corrected() -> None:
    """Each fact here was once accepted, and does not answer that question on its own."""
    labels = {q.id: {f for part in q.parts for f in part.facts} for q in BANK.questions}
    assert labels["ol-02"] == labels["ol-06"] == {"older-loans-transition"}
    assert labels["de-04"] == {"late-release-compensation"}
    assert "gold-purity-adjustment" not in labels["bo-09"]
    assert "ltv-maintained-through-tenor" not in labels["mc-06"]


def test_the_untested_rules_exist_and_no_question_uses_them() -> None:
    used = {f for q in BANK.questions for part in q.parts for f in part.facts}
    assert set(questions.UNTESTED) <= {fact.id for fact in FACTS}
    assert not used & set(questions.UNTESTED)


def test_no_rbi_address_in_the_question_files() -> None:
    for path in EVALUATION.iterdir():
        assert "rbi.org.in" not in path.read_text("utf-8").lower(), path.name


@pytest.mark.parametrize("page", ["gaps", "checklist"])
def test_the_saved_pages_are_up_to_date(page: str) -> None:
    # Not the baseline: it records the search as it was, which session 10 changes.
    name, make = questions.PAGES[page]
    assert (ROOT / "docs" / name).read_text("utf-8") == make(BANK, FACTS), (
        f"Run: goldloan questions {page}"
    )


def test_the_checklist_shows_every_question_and_every_labelled_rule() -> None:
    page = questions.checklist_page(BANK, FACTS)
    assert all(f"**{q.id}** “{q.text}”" in page for q in BANK.questions)
    assert page.index("## Low") < page.index("## Medium") < page.index("## High")
    assert "(ombudsman-faq, paragraph 13, 16, 17 and 21)" in page
    assert "[address in `facts/rbi-current.yaml`]" in page and "http" not in page
    assert "`auction-delay-reported` (bt-auction-delay" in page
    assert "**reported, not a rule**" in page


def test_the_gap_page_puts_the_most_needed_first() -> None:
    page = questions.gap_page(BANK, FACTS)
    rows = [line.split(" | ")[2] for line in page.splitlines() if line.startswith("| ")][2:]
    needed = [int(row.split(":")[0]) for row in rows]
    assert needed == sorted(needed, reverse=True) and min(needed) >= 1
    never = page.split("## No rule will ever")[1]
    assert "A fixed number of days to answer a margin call" in never
    assert "from `ltv-breach-action-is-lender-policy`" in never


# The score


def bank(*entries: dict[str, Any]) -> Bank:
    return Bank(tuple(Question.model_validate(e) for e in entries), (Gap.model_validate(GAP),))


def test_the_score_counts_a_right_rule_and_only_the_right_version() -> None:
    right, wrong_version, half, nothing = questions.score(
        bank(
            ask(label("auction-surplus-refund"), text="surplus"),
            # This finds the 90 per cent of 2020, and the loan is from 2025.
            ask(
                label("older-ltv-limit", "at-loan"),
                text="pandemic",
                lender="commercial-bank",
            ),
            ask(label("auction-surplus-refund"), label("auction-location"), text="surplus"),
            ask(label("auction-surplus-refund"), text="surplus zebra"),
        ),
        FACTS,
    )
    assert right.right == (True,) and right.results >= 1
    assert wrong_version.right == (False,) and wrong_version.results == 1
    assert half.right == (True, False)
    assert (nothing.right, nothing.results) == ((False,), 0)


def test_the_baseline_keeps_other_questions_apart_from_failures() -> None:
    page = questions.baseline_page(
        bank(
            ask(label("auction-surplus-refund"), text="surplus"),
            ask(label("auction-surplus-refund"), text="zebra", style="vague"),
            ask({"tool": "odds"}, text="zebra", outcome="tool"),
            ask({"gap": "example-gap"}, text="surplus", outcome="gap"),
            ask(label("auction-notice"), {"gap": "example-gap"}, text="zebra", outcome="gap"),
            ask({}, text="zebra", outcome="out-of-scope"),
            ask({}, text="zebra", outcome="ask-back", ask_back="Which one?"),
            ask(
                label("auction-surplus-refund"),
                text="surplus",
                outcome="ask-back",
                ask_back="Which one?",
            ),
        ),
        FACTS,
    )
    assert "**1 of 2 answerable questions had a right rule" in page
    assert "| vague | 1 | 0 | 1 |" in page
    assert "in 0 of 1." in page  # the half-answerable one
    assert "| tool | 1 | 1 | 0 |" in page
    assert "| gap | 1 | 0 | 1 |" in page
    assert "| out-of-scope | 1 | 1 | 0 |" in page
    assert "2 questions, of which 1 found nothing. 1 have a rule" in page
    assert "found one for 1 of 1." in page


def test_the_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def run(action: str, where: Path) -> int:
        places = ["--facts", str(ROOT / "facts"), "--questions", str(where)]
        return main(["questions", action, *places, "--out", str(tmp_path)])

    assert run("check", EVALUATION) == 0
    assert "all labels valid" in capsys.readouterr().out
    assert run("gaps", EVALUATION) == 0
    made = (tmp_path / "knowledge-gaps.md").read_bytes()
    assert made == (ROOT / "docs" / "knowledge-gaps.md").read_bytes()
    assert problems(tmp_path, ask(label("auction-notise")))
    capsys.readouterr()
    assert run("check", tmp_path) == 1
    assert "QUESTIONS FAILED\nq-example: no fact called" in capsys.readouterr().err


def test_part_defaults() -> None:
    assert Part(asks="x").when is When.NOW
