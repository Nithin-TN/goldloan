"""The borrower questions that search is scored on: their labels, checks and pages.

A label says which facts answer a question. It is checked against the facts each time, so a fact
that is renamed or that ends cannot leave a dead label behind. See docs/decisions/08.
"""

import re
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from goldloan import store
from goldloan.facts import (
    NOT_OFFICIAL,
    Confidence,
    Country,
    Fact,
    Kind,
    Lender,
    Slug,
    Text,
    read_entries,
)

QUESTIONS_FILE = "questions-tuning.yaml"
GAPS_FILE = "gaps.yaml"
TRANSITION = "older-loans-transition"
SHOWN = 5  # a right answer counts only among the first five
# Rules that session 9B should write a question for. Take one out when a question uses it.
UNTESTED = (
    "assay-certificate",
    "published-valuation-method",
    "witness-for-illiterate-borrower",
    "late-release-reasons",
    "older-auction-reserve-price",
)
Unknown = Literal["unknown"]


class QuestionError(Exception):
    """The questions are not fit to score with. The message lists every problem found."""


class Origin(StrEnum):
    DRAFTED = "drafted"
    REAL = "real"  # only a question that the user passed on from a person


class Style(StrEnum):
    PLAIN = "plain"
    MISSPELLED = "misspelled"
    VAGUE = "vague"
    TWO_PART = "two-part"
    WRONG_ASSUMPTION = "wrong-assumption"
    KEYWORDS = "keywords"


class Topic(StrEnum):
    MARGIN_CALL = "margin-call"
    AUCTION = "auction"
    CHARGES = "charges"
    RENEWAL = "renewal"
    BORROWING = "borrowing"
    GOLD_RETURN = "gold-return"
    COMPLAINTS = "complaints"
    OLDER_LOAN = "older-loan"
    DEATH = "death"
    OUT_OF_SCOPE = "out-of-scope"


class Outcome(StrEnum):
    ANSWERABLE = "answerable"
    TOOL = "tool"  # the calculator or the odds, not a rule
    GAP = "gap"  # fair to expect an answer, and at least one part has none
    ASK_BACK = "ask-back"  # too unclear to answer before one short question back
    OUT_OF_SCOPE = "out-of-scope"


class When(StrEnum):
    NOW = "now"  # the rules on the day the question is asked
    AT_LOAN = "at-loan"  # the rules on the day the loan was made


class Sure(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Part(_Strict):
    """One thing the borrower asks. It has facts, a gap or a tool, never two of them."""

    asks: Text
    when: When = When.NOW
    facts: tuple[Slug, ...] = ()  # any ONE of these is a right answer
    not_settled: bool = False  # the honest answer is "not settled", so unverified facts may count
    gap: Slug | None = None  # an id in gaps.yaml
    tool: Literal["calculator", "odds"] | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        if sum((bool(self.facts), self.gap is not None, self.tool is not None)) > 1:
            raise ValueError("a part has facts, a gap or a tool, never two of them")
        if len(set(self.facts)) < len(self.facts):
            raise ValueError("a fact is listed twice")
        return self


class Question(_Strict):
    id: Slug
    text: Text  # exactly what the borrower types
    origin: Origin
    style: Style
    topic: Topic
    country: Country
    lender: Lender | Unknown
    asked_on: date
    loan_date: date | Unknown
    parts: tuple[Part, ...]
    outcome: Outcome
    ask_back: Text | None = None  # the one short question to ask first; facts may follow the reply
    web_trap: bool = False  # a popular page differs from the RBI's text; note says which
    sure: Sure
    note: Text | None = None
    label_checked: bool  # false until the user has checked it

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if not self.parts:
            raise ValueError("a question needs at least one part")
        given = [part.facts or part.gap or part.tool for part in self.parts]
        if self.outcome is Outcome.OUT_OF_SCOPE:
            if self.ask_back:
                raise ValueError("an out-of-scope question has an ask_back")
            if any(given):
                raise ValueError("an out-of-scope question has facts, a gap or a tool")
        elif (self.ask_back is not None) != (self.outcome is Outcome.ASK_BACK):
            raise ValueError("ask_back and the outcome ask-back go together")
        elif self.outcome is Outcome.ASK_BACK:
            pass  # until the borrower replies, a part may have nothing
        elif not all(given):
            raise ValueError(f"{self.outcome}: a part has no fact, gap or tool")
        else:
            has_gap = any(part.gap for part in self.parts)
            has_tool = any(part.tool for part in self.parts)
            right = Outcome.GAP if has_gap else Outcome.TOOL if has_tool else Outcome.ANSWERABLE
            if self.outcome is not right:
                raise ValueError(f"outcome is {self.outcome}, but its parts make it {right}")
        if self.web_trap and not self.note:
            raise ValueError("a web trap needs a note naming the page and the difference")
        if self.loan_date == "unknown":
            if any(part.when is When.AT_LOAN for part in self.parts):
                raise ValueError("a part is at-loan, but the loan date is unknown")
        elif self.loan_date > self.asked_on:
            raise ValueError("loan_date is after asked_on")
        return self


class Gap(_Strict):
    """A missing rule, and where its answer lives."""

    id: Slug
    topic: Topic
    missing: Text
    source: Kind | Literal["none"]  # the kind of document that would settle it
    where: Text  # title and paragraph, "Lender's own policy" or "Not found"
    never: bool  # no rule will ever give one answer, because it is left to the lender
    answered_by: Slug | None = None  # a fact that already says there is no fixed rule


@dataclass(frozen=True)
class Bank:
    questions: tuple[Question, ...]
    gaps: tuple[Gap, ...]


# Loading and checking


def load(directory: Path, facts: Sequence[Fact]) -> Bank:
    """Every question and gap, or QuestionError listing all the problems."""
    found, problems = read_entries(directory / QUESTIONS_FILE, Question)
    gaps, bad = read_entries(directory / GAPS_FILE, Gap)
    problems += bad
    bank = Bank(tuple(found), tuple(gaps))
    problems += check(bank, facts)
    if not found and not problems:
        problems.append(f"no questions found in {directory}")
    if problems:
        raise QuestionError("\n".join(problems))
    return bank


def check(bank: Bank, facts: Sequence[Fact]) -> list[str]:
    problems: list[str] = []
    ids: set[str] = set()
    texts: dict[str, str] = {}
    known = {gap.id for gap in bank.gaps}
    for question in bank.questions:
        name = question.id
        if name in ids:
            problems.append(f"{name}: two questions have this id")
        ids.add(name)
        same = texts.setdefault(_plain(question.text), name)
        if same != name:
            problems.append(f"{name}: same text as {same}")
        problems += [f"{name}: {found}" for found in _personal(question)]
        for part in question.parts:
            for fact_id in part.facts:
                try:
                    applying(question, part, fact_id, facts)
                except LookupError as error:
                    problems.append(f"{name}: {error.args[0]}")
            if part.gap and part.gap not in known:
                problems.append(f"{name}: no gap called {part.gap} in {GAPS_FILE}")
    if len(known) < len(bank.gaps):
        problems.append(f"{GAPS_FILE}: two gaps have the same id")
    fact_ids = {fact.id for fact in facts}
    for gap in bank.gaps:
        if gap.answered_by and gap.answered_by not in fact_ids:
            problems.append(f"{GAPS_FILE}: {gap.id}: no fact called {gap.answered_by}")
        if not _needed_by(gap, bank):
            problems.append(f"{GAPS_FILE}: {gap.id}: no question needs it")
    return problems


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


_EMAIL = re.compile(r"\S+@\S+")
_LONG_NUMBER = re.compile(r"(?:\d[ ()\-]*){8,}")


def _personal(question: Question) -> list[str]:
    """Anything that could identify a person. The dates have fields of their own."""
    written = " | ".join([question.text, question.note or "", *(p.asks for p in question.parts)])
    problems: list[str] = []
    if _EMAIL.search(written):
        problems.append("looks like an email or payment address")
    if _LONG_NUMBER.search(written):
        problems.append("looks like a phone or account number")
    return problems


def applying(question: Question, part: Part, fact_id: str, facts: Iterable[Fact]) -> list[Fact]:
    """The versions of a fact that answer this part, or LookupError saying why none does.

    An unknown lender needs a fact that holds for every type of lender, or for none in particular.
    """
    found = [fact for fact in facts if fact.id == fact_id]
    if not found:
        raise LookupError(f"no fact called {fact_id}")
    if not (here := [fact for fact in found if fact.country == question.country]):
        raise LookupError(f"{fact_id} is not a rule in {question.country}")

    wanted = list(Lender) if question.lender == "unknown" else [question.lender]
    theirs = [fact for fact in here if fact.lender in (None, *wanted)]
    if not _covers(theirs, wanted):
        covers = ", ".join(sorted({str(fact.lender) for fact in here}))
        raise LookupError(f"{fact_id} covers {covers}, and the lender is {question.lender}")

    on = question.asked_on if part.when is When.NOW else question.loan_date
    in_force = [fact for fact in theirs if _holds(fact, on, question.loan_date)]
    if not _covers(in_force, wanted):
        raise LookupError(f"{fact_id} was not in force on {on} ({part.when})")

    settled = [f for f in in_force if part.not_settled or f.confidence != Confidence.UNVERIFIED]
    if not _covers(settled, wanted):
        raise LookupError(f"{fact_id} is unverified, so it answers only a not_settled part")
    return settled


def _covers(facts: list[Fact], wanted: list[Lender]) -> bool:
    lenders = {fact.lender for fact in facts}
    return None in lenders or lenders >= set(wanted)


def _holds(fact: Fact, on: date | str, loan_date: date | str) -> bool:
    if isinstance(on, date) and fact.starts <= on <= fact.ends:
        return True
    # What the RBI said about loans already made is the answer for those loans, even after it ended.
    return fact.id == TRANSITION and isinstance(loan_date, date) and loan_date <= fact.ends


def _needed_by(gap: Gap, bank: Bank) -> list[Question]:
    return [
        question
        for question in bank.questions
        if any(
            part.gap == gap.id or (gap.answered_by and gap.answered_by in part.facts)
            for part in question.parts
        )
    ]


def counts(bank: Bank) -> list[str]:
    def line(name: str, values: Iterable[str]) -> str:
        found = Counter(values)
        return f"{name}: " + ", ".join(f"{value} {n}" for value, n in found.most_common())

    questions = bank.questions
    checked = sum(question.label_checked for question in questions)
    return [
        f"{len(questions)} questions and {len(bank.gaps)} gaps, all labels valid",
        line("Topic", (q.topic for q in questions)),
        line("Style", (q.style for q in questions)),
        line("Outcome", (q.outcome for q in questions)),
        line("Lender", (q.lender for q in questions)),
        line("Origin", (q.origin for q in questions)),
        f"Web traps: {sum(q.web_trap for q in questions)}. Labels checked by a person: {checked}",
    ]


# The pages


def gap_page(bank: Bank, facts: Sequence[Fact]) -> str:
    """docs/knowledge-gaps.md, most-needed first."""
    ranked = sorted(bank.gaps, key=lambda gap: (-len(_needed_by(gap, bank)), gap.id))
    missing = [gap for gap in ranked if not gap.answered_by]
    lines = [
        "# What the knowledge base cannot answer yet",
        "",
        "Made by `goldloan questions gaps` from the files in `evaluation/`. Do not edit it here.",
        "",
        "Nothing here is a fact in the knowledge base yet. A paragraph number is where to start"
        " reading, not a checked rule.",
        "",
        "| Missing | Topic | Questions | What would settle it | Where it lives |",
        "| --- | --- | --- | --- | --- |",
    ]
    for gap in missing:
        needed = _needed_by(gap, bank)
        names = f"{len(needed)}: " + ", ".join(question.id for question in needed)
        lines.append(f"| {gap.missing} | {gap.topic} | {names} | {gap.source} | {gap.where} |")
    lines += [
        "",
        "## No rule will ever fill these",
        "",
        "The RBI's text leaves them to the lender. The honest answer is to say so, and to tell the"
        " borrower to ask for the lender's policy in writing.",
        "",
    ]
    for gap in ranked:
        if gap.never:
            known = f" We can already say so, from `{gap.answered_by}`." if gap.answered_by else ""
            lines.append(f"- **{gap.missing}.** {gap.where}.{known}")
    lines += [
        "",
        "## Also for session 9B",
        "",
        "- `late-release-compensation` says only “borrower”. It should say “borrower or legal"
        " heirs”, as the RBI's paragraph does.",
        "- No question tests these rules yet: " + ", ".join(f"`{i}`" for i in UNTESTED) + ".",
    ]
    return "\n".join(lines) + "\n"


_RBI_ADDRESS = re.compile(r"https?://\S*rbi\.org\.in[^\s.]*", re.IGNORECASE)


def checklist_page(bank: Bank, facts: Sequence[Fact]) -> str:
    """docs/session-09-checklist.md, the least certain labels first."""
    order = list(Sure)
    lines = [
        "# Session 9: check the labels by hand",
        "",
        "Made by `goldloan questions checklist`. For each question, ask only: does this rule answer"
        " it? The least certain labels come first. The name after a rule is its document's entry in"
        " `facts/documents.yaml`. There are no links to the RBI's pages, for the reason in"
        " [this decision](decisions/07-no-rbi-links.md).",
        "",
        "Where a question has several rules, any one of them must be a right answer on its own."
        " When you agree, say so by its name, and `label_checked` becomes `yes`.",
    ]
    for sure in order:
        chosen = [question for question in bank.questions if question.sure is sure]
        lines += ["", f"## {str(sure).capitalize()} confidence: {len(chosen)}", ""]
        for question in chosen:
            lines += _checklist_entry(question, facts)
    return "\n".join(lines).rstrip() + "\n"


_MEANING = {
    Outcome.ANSWERABLE: "We can answer this.",
    Outcome.TOOL: "The reply is our calculator or odds, not a rule.",
    Outcome.GAP: "We cannot fully answer this yet.",
    Outcome.ASK_BACK: "We ask one short question first.",
    Outcome.OUT_OF_SCOPE: "We should politely refuse.",
}


def _checklist_entry(question: Question, facts: Sequence[Fact]) -> list[str]:
    loan = question.loan_date if question.loan_date == "unknown" else f"{question.loan_date:%b %Y}"
    box = "x" if question.label_checked else " "
    lines = [
        f"- [{box}] **{question.id}** “{question.text}”",
        f"  - Lender: {question.lender}. Loan: {loan}. {_MEANING[question.outcome]}",
    ]
    if question.ask_back:
        lines.append(f"  - We ask: “{question.ask_back}”")
    for part in question.parts:
        if part.gap:
            lines.append(f"  - *{part.asks}*: **no rule yet** (`{part.gap}`)")
        elif part.tool:
            lines.append(f"  - *{part.asks}*: **{part.tool}**")
        elif not part.facts and question.ask_back:
            lines.append(f"  - *{part.asks}*: **depends on the reply**")
        elif not part.facts:
            lines.append(f"  - *{part.asks}*: **refuse**")
        for fact_id in part.facts:
            versions = applying(question, part, fact_id, facts)
            fact = max(versions, key=lambda version: version.starts)
            kind = " · **reported, not a rule**" if fact.kind in NOT_OFFICIAL else ""
            words = _RBI_ADDRESS.sub("[address in `facts/rbi-current.yaml`]", fact.statement)
            source = f"{fact.document}, paragraph {fact.source_paragraph}"
            lines.append(f"  - *{part.asks}*: `{fact_id}` ({source}){kind}. {words}")
    if question.note:
        lines.append(f"  - Note: {question.note}")
    return lines


# The starting point


@dataclass(frozen=True)
class Score:
    question: Question
    results: int  # how many rules the search showed
    right: tuple[bool, ...]  # for each part that has facts, was one in the first five?


def score(bank: Bank, facts: Sequence[Fact]) -> list[Score]:
    """Today's search on every question, with the right lender when it is known."""
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "facts.db"
        store.build(facts, db)
        return [_score(question, facts, db) for question in bank.questions]


def _score(question: Question, facts: Sequence[Fact], db: Path) -> Score:
    lender = None if question.lender == "unknown" else question.lender
    found = store.as_shown(store.search(db, question.text, lender, question.country))
    top = {(f.id, f.lender, f.starts) for versions in found[:SHOWN] for f in versions}
    right: list[bool] = []
    for part in question.parts:
        if part.facts:
            answers = [f for i in part.facts for f in applying(question, part, i, facts)]
            right.append(any((f.id, f.lender, f.starts) in top for f in answers))
    return Score(question, len(found), tuple(right))


def baseline_page(bank: Bank, facts: Sequence[Fact]) -> str:
    """docs/search-baseline.md: the number that a better search has to beat."""
    scores = score(bank, facts)
    main = [s for s in scores if s.question.outcome is Outcome.ANSWERABLE]
    asked = [s for s in scores if s.question.outcome is Outcome.ASK_BACK]
    halves = [s for s in scores if s.question.outcome in (Outcome.GAP, Outcome.TOOL) and s.right]
    ready = [s for s in asked if s.right]
    nothing = sum(not s.results for s in main)
    lines = [
        "# Search before any change",
        "",
        "Made by `goldloan questions baseline`, with the search as it was in session 9A: every word"
        " must match. Run it again if a question or its label changes before session 10.",
        "",
        f"**{_part(sum(all(s.right) for s in main), len(main))} answerable questions had a right"
        f" rule in the first {SHOWN} for every part. {_part(nothing, len(main))} found nothing.**",
        "",
        "A right rule is one of the labelled facts, in the version that applies to the borrower's"
        " lender and date. An old version of the same rule does not count.",
        "",
        "## Answerable questions",
        "",
        *_table("Topic", main, lambda s: s.question.topic),
        "",
        *_table("Style", main, lambda s: s.question.style),
        "",
        *_table("Web trap", main, lambda s: "yes" if s.question.web_trap else "no"),
        "",
        "## Half-answerable questions",
        "",
        f"{len(halves)} questions have a rule for one part and not for another. The search found"
        f" the part we can answer in {_part(sum(all(s.right) for s in halves), len(halves))}.",
        "",
        "## Questions we ask something back first",
        "",
        "These are not failures of the search. They are too unclear to answer until the borrower"
        " replies.",
        "",
        f"{len(asked)} questions, of which {sum(not s.results for s in asked)} found nothing."
        f" {len(ready)} have a rule that may help after the reply, and the search found one for"
        f" {_part(sum(all(s.right) for s in ready), len(ready))}.",
        "",
        "## Questions with no rule to find",
        "",
        "These are not failures of the search. Finding nothing is right here, and finding something"
        " risks showing a rule that does not answer the question.",
        "",
        "| Outcome | Questions | Found nothing | Found something |",
        "| --- | --- | --- | --- |",
    ]
    for outcome in (Outcome.TOOL, Outcome.GAP, Outcome.OUT_OF_SCOPE):
        chosen = [s for s in scores if s.question.outcome is outcome and not s.right]
        empty = sum(not s.results for s in chosen)
        lines.append(f"| {outcome} | {len(chosen)} | {empty} | {len(chosen) - empty} |")
    return "\n".join(lines) + "\n"


def _part(some: int, whole: int) -> str:
    return f"{some} of {whole}"


def _table(name: str, scores: list[Score], key: Callable[[Score], str]) -> list[str]:
    lines = [
        f"| {name} | Questions | Right in the first {SHOWN} | Found nothing |",
        "| --- | --- | --- | --- |",
    ]
    for value in dict.fromkeys(key(s) for s in scores):
        chosen = [s for s in scores if key(s) == value]
        right = sum(all(s.right) for s in chosen)
        empty = sum(not s.results for s in chosen)
        lines.append(f"| {value} | {len(chosen)} | {right} | {empty} |")
    return lines


PAGES: dict[str, tuple[str, Callable[[Bank, Sequence[Fact]], str]]] = {
    "gaps": ("knowledge-gaps.md", gap_page),
    "baseline": ("search-baseline.md", baseline_page),
    "checklist": ("session-09-checklist.md", checklist_page),
}
